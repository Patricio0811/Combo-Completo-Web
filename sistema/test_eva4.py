"""Evaluación 4 (Ingeniería de Software): matriz de 13 casos de prueba.

F-01 a F-04: pruebas funcionales de los flujos críticos (inventario y pedidos).
S-01 a S-07: pruebas de seguridad según el OWASP Top 10 (2021).

Ejecutar:  python manage.py test sistema.test_eva4 -v 2
Cada prueba documenta en su docstring el flujo y el resultado esperado; el mensaje de
cada aserción indica el resultado obtenido cuando la prueba falla.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.test import TestCase
from django.urls import reverse

from .models import Insumo, Pedido, Producto, Receta, RegistroAuditoria, Usuario
from .test_seguridad import SQLI, TABLAS, XSS, hallazgos_xss

RAIZ = Path(settings.BASE_DIR)
CLAVE = "Clave-Segura-2026"


class Base(TestCase):
    def setUp(self):
        mk = lambda n: Usuario.objects.create_user(n, password=CLAVE, rol=n)
        self.garzon, self.cocina, self.cajero, self.admin = (mk(n) for n in ("garzon", "cocina", "cajero", "admin"))
        self.pan = Insumo.objects.create(nombre="Pan", stock_actual=10, stock_minimo=1)
        self.prod = Producto.objects.create(nombre="Completo italiano", precio=3200)
        Receta.objects.create(producto=self.prod, insumo=self.pan, cantidad_por_unidad=1)

    def pedido_api(self, canal="retiro", datos=None, cantidad=1):
        cuerpo = {"canal": canal, "datos": datos if datos is not None else {"nombre": "Juan"},
                  "items": [{"producto": self.prod.pk, "cantidad": cantidad}]}
        self.client.force_login(self.garzon)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("api_pedido_crear"), json.dumps(cuerpo), content_type="application/json")

    def ingresar(self, usuario, clave):
        return self.client.post(reverse("login"), {"username": usuario, "password": clave})


# ============================================================ PRUEBAS FUNCIONALES
class PruebasFuncionales(Base):
    def test_F01_valores_limite_en_precio_y_stock(self):
        """F-01 · Productos e inventario · precios y stock inválidos se rechazan; los mínimos válidos se aceptan."""
        self.client.force_login(self.admin)
        receta_vacia = {"recetas-TOTAL_FORMS": "0", "recetas-INITIAL_FORMS": "0",
                        "recetas-MIN_NUM_FORMS": "0", "recetas-MAX_NUM_FORMS": "1000"}
        for i, precio in enumerate(["-5", "abc", "0", "1e3", "99999999999999999999"]):
            self.client.post(reverse("producto_crear"), {"nombre": f"Malo {i}", "precio": precio, "activo": "on", **receta_vacia})
        for i, stock in enumerate(["-5", "abc", "99999999999999999999"]):
            self.client.post(reverse("insumo_crear"), {"nombre": f"Malo {i}", "unidad": "un", "stock_actual": stock, "stock_minimo": "0"})
        aceptados = Producto.objects.filter(nombre__startswith="Malo").count() + Insumo.objects.filter(nombre__startswith="Malo").count()
        self.assertEqual(aceptados, 0, f"Se aceptaron {aceptados} de las 8 entradas inválidas")

        self.client.post(reverse("producto_crear"), {"nombre": "Bueno", "precio": "1", "activo": "on", **receta_vacia})
        self.client.post(reverse("insumo_crear"), {"nombre": "Bueno", "unidad": "kg", "stock_actual": "0,5", "stock_minimo": "0"})
        self.assertEqual(Producto.objects.get(nombre="Bueno").precio, 1)
        self.assertEqual(Insumo.objects.get(nombre="Bueno").stock_actual, Decimal("0.5"))

    def test_F02_stock_insuficiente_y_limite_exacto(self):
        """F-02 · Pedido · pedir más que el stock se rechaza sin guardar nada; pedir exactamente el stock se acepta."""
        r = self.pedido_api(cantidad=11)
        self.assertEqual(r.status_code, 400)
        self.assertIn("No hay stock suficiente", r.json()["error"])
        self.pan.refresh_from_db()
        self.assertEqual((Pedido.objects.count(), self.pan.stock_actual), (0, Decimal(10)))

        r = self.pedido_api(cantidad=10)
        self.assertEqual(r.status_code, 200)
        self.pan.refresh_from_db()
        self.assertEqual(self.pan.stock_actual, Decimal(0))

    def test_F03_cantidad_no_entera_se_rechaza(self):
        """F-03 · Pedido · una cantidad como 1.5 no debe convertirse en silencio en 1."""
        for cantidad in (1.5, "1.5", "abc", True, 1000):
            r = self.pedido_api(cantidad=cantidad)
            self.assertEqual(r.status_code, 400,
                             f"cantidad={cantidad!r}: HTTP {r.status_code}, se crearon {Pedido.objects.count()} pedidos")
        self.assertEqual(Pedido.objects.count(), 0)

    def test_F04_telefono_y_direccion_validos_en_domicilio(self):
        """F-04 · Domicilio · teléfono con letras o de 500 caracteres debe rechazarse; uno chileno válido, aceptarse."""
        base = {"nombre": "Ana", "direccion": "Manuel Señoret 123", "envio": "1500"}
        for tel in ("abc!!", "1" * 500, "<script>1</script>"):
            r = self.pedido_api("domicilio", {**base, "telefono": tel})
            self.assertEqual(r.status_code, 400, f"Teléfono {tel[:20]!r}: HTTP {r.status_code}, fue aceptado")
        r = self.pedido_api("domicilio", {**base, "telefono": "+56 9 1234 5678", "direccion": "x" * 300})
        self.assertEqual(r.status_code, 400, "Dirección de 300 caracteres aceptada")
        self.assertEqual(Pedido.objects.count(), 0)

        r = self.pedido_api("domicilio", {**base, "telefono": "+56 9 1234 5678"})
        self.assertEqual(r.status_code, 200)


# ============================================================ PRUEBAS DE SEGURIDAD
class _ScriptsEnLinea(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hallazgos, self._en_script = [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for nombre, _ in attrs:
            if nombre.lower().startswith("on"):
                self.hallazgos.append(f"<{tag} {nombre}=…>")
        if tag == "script" and not a.get("src") and a.get("type") != "application/json":
            self._en_script = True

    def handle_data(self, data):
        if self._en_script and data.strip():
            self.hallazgos.append("<script> en línea")

    def handle_endtag(self, tag):
        if tag == "script":
            self._en_script = False


class PruebasSeguridad(Base):
    def test_S01_A07_fuerza_bruta_en_el_login(self):
        """S-01 · A07 Autenticación · tras varios intentos fallidos el login se bloquea y la clave correcta no entra."""
        codigos = [self.ingresar("cocina", f"mala-{i}").status_code for i in range(12)]
        r = self.ingresar("cocina", CLAVE)
        self.assertNotIn("_auth_user_id", self.client.session,
                         f"La clave correcta inició sesión tras 12 intentos (HTTP {r.status_code})")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(codigos[5:], [429] * 7, f"Códigos de los intentos: {codigos}")

    def test_S02_A05_cabeceras_de_seguridad(self):
        """S-02 · A05 Configuración · las respuestas llevan CSP, Permissions-Policy, nosniff y anti-clickjacking."""
        r = self.client.get(reverse("login"))
        faltan = [c for c in ("Content-Security-Policy", "Permissions-Policy", "X-Content-Type-Options", "X-Frame-Options")
                  if c not in r.headers]
        self.assertEqual(faltan, [], f"Cabeceras ausentes: {faltan}")
        self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
        self.assertEqual((r.headers["X-Content-Type-Options"], r.headers["X-Frame-Options"]), ("nosniff", "DENY"))

    def test_S02b_A05_revision_de_despliegue_sin_advertencias(self):
        """S-02b · A05 Configuración · `manage.py check --deploy` con DEBUG=False no reporta advertencias."""
        entorno = {**os.environ, "DJANGO_DEBUG": "False", "DJANGO_SECRET_KEY": secrets.token_urlsafe(50),
                   "DJANGO_ALLOWED_HOSTS": "combo.example.com", "DATABASE_URL": ""}
        r = subprocess.run([sys.executable, "manage.py", "check", "--deploy"], cwd=RAIZ, env=entorno,
                           capture_output=True, text=True, timeout=120)
        salida = (r.stdout + r.stderr).strip()
        self.assertIn("no issues", salida, f"check --deploy informó:\n{salida}")

    def test_S02c_A05_pantallas_sin_scripts_en_linea(self):
        """S-02c · A05 Configuración · ninguna pantalla trae <script> ni manejadores on…= en línea (requisito de una CSP estricta)."""
        self.client.force_login(self.admin)
        hallazgos = {}
        for nombre in ("productos", "inventario", "reportes", "auditoria", "respaldo", "caja", "garzon", "cocina"):
            p = _ScriptsEnLinea()
            p.feed(self.client.get(reverse(nombre)).content.decode())
            if p.hallazgos:
                hallazgos[nombre] = sorted(set(p.hallazgos))
        self.assertEqual(hallazgos, {}, f"Código en línea: {hallazgos}")

    def test_S03_A01_control_de_acceso_por_rol(self):
        """S-03 · A01 Pérdida de control de acceso · cada rol solo llega a sus pantallas; los anónimos van al login."""
        solo_admin = ["inventario", "reportes", "auditoria", "respaldo", "productos", "producto_crear", "insumo_crear"]
        for usuario in (self.garzon, self.cocina, self.cajero):
            self.client.force_login(usuario)
            for nombre in solo_admin:
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 403, f"{usuario.rol} entró a {nombre}")
            self.assertEqual(self.client.post(reverse("respaldo")).status_code, 403, f"{usuario.rol} descargó el respaldo")
        self.client.logout()
        for nombre in solo_admin + ["garzon", "cocina", "caja"]:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r["Location"].startswith(reverse("login")), f"Anónimo en {nombre}: {r['Location']}")

        otro = Usuario.objects.create_user("garzon2", password=CLAVE, rol="garzon")
        pedido = self.pedido_api()
        Pedido.objects.filter(pk=pedido.json()["id"]).update(estado="listo")
        self.client.force_login(otro)
        self.client.post(reverse("api_entregar", args=[pedido.json()["id"]]))
        self.assertEqual(Pedido.objects.get(pk=pedido.json()["id"]).estado, "listo", "Un garzón entregó el pedido de otro")

    def test_S04_A03_inyeccion_sql_y_xss(self):
        """S-04 · A03 Inyección · cargas SQL no autentican ni alteran tablas; cargas XSS quedan inertes en Caja."""
        def conteos():
            with connection.cursor() as c:
                return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLAS}
        antes = conteos()
        for carga in SQLI:
            r = self.ingresar(carga, carga)
            self.assertLess(r.status_code, 500)
            self.assertNotIn("_auth_user_id", self.client.session, f"La carga {carga!r} inició sesión")
        self.client.force_login(self.admin)
        for carga in SQLI:
            for params in ({"desde": carga}, {"hasta": carga}, {"canal": carga}, {"agrupar": carga}, {"periodo": carga}):
                self.assertLess(self.client.get(reverse("reportes"), params).status_code, 500)
            self.client.post(reverse("producto_crear"), {"nombre": carga, "precio": carga})
        self.assertEqual(conteos(), antes, "Las cargas SQL modificaron tablas")

        for carga in XSS:
            self.assertEqual(self.pedido_api(datos={"nombre": carga}).status_code, 200)
        self.client.force_login(self.cajero)
        self.assertEqual(hallazgos_xss(self.client.get(reverse("caja")).content.decode()), [])

    def test_S05_A09_registro_de_intentos_fallidos(self):
        """S-05 · A09 Registro y monitoreo · cada intento fallido queda en auditoría con usuario e IP, sin la clave."""
        for i in range(3):
            self.ingresar("cajero", f"incorrecta-{i}")
        registros = RegistroAuditoria.objects.filter(accion="login_fallido")
        self.assertEqual(registros.count(), 3, f"{registros.count()} registros en auditoría")
        for r in registros:
            self.assertEqual(r.detalle.get("usuario"), "cajero")
            self.assertTrue(r.detalle.get("ip"))
            self.assertNotIn("incorrecta", json.dumps(r.detalle), "La clave quedó guardada en la auditoría")

    def test_S06_A07_vencimiento_de_la_sesion(self):
        """S-06 · A07 Autenticación · la sesión dura como máximo un turno (12 horas) y la cookie es HttpOnly."""
        r = self.ingresar("garzon", CLAVE)
        self.assertEqual(r.status_code, 302)
        horas = self.client.session.get_expiry_age() / 3600
        self.assertLessEqual(horas, 12, f"La sesión dura {horas:.0f} horas")
        cookie = r.cookies[settings.SESSION_COOKIE_NAME]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")

    def test_S07_A02_sin_archivos_sensibles_versionados(self):
        """S-07 · A02 Exposición de datos · el repositorio no versiona datos, claves, bases ni respaldos."""
        if not shutil.which("git") or not (RAIZ / ".git").exists():
            self.skipTest("No es un repositorio de Git")
        archivos = subprocess.run(["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True).stdout.splitlines()
        prohibido = re.compile(r"(^|/)(datos\.json|\.env)$|\.(sqlite3|ccbk|pem|key)$")
        self.assertEqual([a for a in archivos if prohibido.search(a)], [])
