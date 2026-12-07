"""Categorías (tipos de producto): la lista de Productos y la pantalla del garzón agrupan por categoría, y cada
producto se puede asignar a una."""
from io import StringIO
import importlib
import json
import re
from decimal import Decimal

from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.urls import reverse

from .models import Categoria, ComponenteCombo, Producto, Usuario
from .tests import Base


class CategoriasBase(Base):
    def setUp(self):
        super().setUp()
        Categoria.objects.all().delete()                 # parte sin las categorías que crea la migración inicial
        self.completos = Categoria.objects.create(nombre="Completos", orden=1)
        self.combos = Categoria.objects.create(nombre="Combos", orden=2)
        self.pichangas = Categoria.objects.create(nombre="Pichangas", orden=3)     # sin productos
        self.prod.nombre = "Completo italiano"; self.prod.categoria = self.completos; self.prod.save()
        self.combo = Producto.objects.create(nombre="Combo 2", precio=5500, categoria=self.combos)
        self.suelto = Producto.objects.create(nombre="Bebida", precio=1500)         # sin categoría
        self.inactivo = Producto.objects.create(nombre="Completo viejo", precio=1000, categoria=self.completos, activo=False)

    def seccion(self, html, id_):
        m = re.search(rf'<section class="categoria-lista" id="{id_}">(.*?)</section>', html, re.S)
        return m.group(1) if m else None


class ClasificacionAutomaticaTests(CategoriasBase):
    """La migración asigna por nombre solo cuando está claro; lo demás queda sin categoría."""

    def test_reglas_por_nombre(self):
        clasificar = importlib.import_module("sistema.migrations.0010_categorias_iniciales").clasificar
        casos = {"Completo italiano": "Completos", "Completo AS": "Completos", "Combo 2": "Combos", "Combo Churrasco": "Combos",
                 "Pichanga familiar": "Pichangas", "Milanesa a lo pobre": "Milanesas", "Milanesa": "Milanesas",
                 "Sándwich de lomito": "Sándwiches", "Sandwich ave": "Sándwiches", "Churrasco italiano": "Sándwiches",
                 "Hamburguesa": "Sándwiches", "Barros Luco": "Sándwiches", "Porción de papas": "Porciones",
                 "Papas fritas": "Porciones", "Bebida 350 cc": None, "Jugo natural": None, "": None}
        for nombre, esperado in casos.items():
            self.assertEqual(clasificar(nombre), esperado, nombre)
        self.assertEqual(clasificar("Lo que sea", es_combo=True), "Combos")          # un producto con componentes es un combo


class MigracionDeCategoriasTests(TransactionTestCase):
    """Prueba la migración de datos de verdad: productos que ya existían antes de que hubiera categorías."""

    def test_asigna_los_productos_existentes_sin_pisar_los_que_ya_tienen_categoria(self):
        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate([("sistema", "0009_categorias")])                        # estado anterior a la asignación
        apps = ejecutor.loader.project_state([("sistema", "0009_categorias")]).apps
        P, C, CC, Cat = (apps.get_model("sistema", m) for m in ("Producto", "ComponenteCombo", "ComponenteCombo", "Categoria"))
        Producto_, Cat_ = apps.get_model("sistema", "Producto"), apps.get_model("sistema", "Categoria")
        Cat_.objects.all().delete()
        a = Producto_.objects.create(nombre="Completo italiano", precio=3200)
        b = Producto_.objects.create(nombre="Papas fritas", precio=2500)
        c = Producto_.objects.create(nombre="Bebida", precio=1500)
        d = Producto_.objects.create(nombre="Oferta de la casa", precio=5000)              # nombre sin pistas, pero es un combo
        ComponenteCombo_ = apps.get_model("sistema", "ComponenteCombo")
        g = ComponenteCombo_.objects.create(combo=d, nombre="Plato", cantidad=1)
        g.opciones.add(a)
        propia = Cat_.objects.create(nombre="Mi categoría", orden=9)
        e = Producto_.objects.create(nombre="Milanesa", precio=4000, categoria=propia)      # ya tenía categoría: no se toca
        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate([("sistema", "0010_categorias_iniciales")])
        apps = ejecutor.loader.project_state([("sistema", "0010_categorias_iniciales")]).apps
        P = apps.get_model("sistema", "Producto")
        nombre = lambda pk: (P.objects.get(pk=pk).categoria.nombre if P.objects.get(pk=pk).categoria_id else None)
        self.assertEqual((nombre(a.pk), nombre(b.pk), nombre(c.pk), nombre(d.pk), nombre(e.pk)),
                         ("Completos", "Porciones", None, "Combos", "Mi categoría"))
        self.assertEqual(list(apps.get_model("sistema", "Categoria").objects.filter(nombre__in=[
            "Completos", "Combos", "Pichangas", "Porciones", "Milanesas", "Sándwiches"]).values_list("nombre", flat=True).order_by("orden")),
            ["Completos", "Combos", "Pichangas", "Porciones", "Milanesas", "Sándwiches"])


class ListaAgrupadaTests(CategoriasBase):
    def _html(self):
        self.client.force_login(self.admin)
        return self.client.get(reverse("productos")).content.decode()

    def test_los_productos_aparecen_dentro_de_su_categoria(self):
        html = self._html()
        comp, comb, sin = (self.seccion(html, f"cat-{self.completos.pk}"), self.seccion(html, f"cat-{self.combos.pk}"), self.seccion(html, "cat-sin"))
        self.assertIn("Completo italiano", comp)
        self.assertIn("Completo viejo", comp)                   # los inactivos también se listan (con su estado)
        self.assertNotIn("Combo 2", comp)
        self.assertIn("Combo 2", comb)
        self.assertIn("Bebida", sin)
        self.assertNotIn("Bebida", comp + comb)

    def test_el_orden_de_las_secciones_sigue_el_orden_de_las_categorias(self):
        html = self._html()
        pos = [html.index(f'id="cat-{c.pk}"') for c in (self.completos, self.combos)] + [html.index('id="cat-sin"')]
        self.assertEqual(pos, sorted(pos))                      # Completos, Combos y al final «Sin categoría»
        self.combos.orden = 0; self.combos.save()
        html = self._html()
        self.assertLess(html.index(f'id="cat-{self.combos.pk}"'), html.index(f'id="cat-{self.completos.pk}"'))

    def test_las_categorias_vacias_no_generan_seccion_pero_si_aparecen_en_el_panel(self):
        html = self._html()
        self.assertIsNone(self.seccion(html, f"cat-{self.pichangas.pk}"))
        panel = html.split('id="categorias"')[1]
        self.assertIn("Pichangas", panel)

    def test_cada_categoria_es_una_lista_desplegable_cerrada_con_su_cantidad(self):
        html = self._html()
        for ancla, nombre, n in ((f"cat-{self.completos.pk}", "Completos", 2), (f"cat-{self.combos.pk}", "Combos", 1),
                                 ("cat-sin", "Sin categoría", 1)):
            seccion = self.seccion(html, ancla)
            self.assertIn(f'<details class="desplegable" data-lista="{ancla}">', seccion)      # sin «open»: parte cerrada
            titulo = re.search(r"<summary>.*?</summary>", seccion, re.S).group(0)
            self.assertRegex(titulo, rf'{nombre}\s*<span class="etq">{n}</span>')

    def test_sin_productos_se_muestra_el_mensaje_vacio(self):
        Producto.objects.all().delete()
        self.assertIn("No hay productos", self._html())

    def test_cada_fila_trae_el_selector_para_cambiar_la_categoria(self):
        html = self._html()
        self.assertIn(f'action="{reverse("producto_categoria", args=[self.suelto.pk])}"', html)
        fila = html.split(f'action="{reverse("producto_categoria", args=[self.prod.pk])}"')[1].split("</form>")[0]
        self.assertIn(f'<option value="{self.completos.pk}" selected>', fila)          # su categoría actual viene marcada
        self.assertIn("— Sin categoría —", fila)

    def test_nombres_hostiles_de_categoria_se_escapan(self):
        xss = '<img src=x onerror=alert("XSS-7731")>'
        self.completos.nombre = xss; self.completos.save()
        html = self._html()
        self.assertNotIn("<img src=x onerror", html)
        self.assertIn("&lt;img src=x onerror", html)


class AsignarCategoriaTests(CategoriasBase):
    BASE = {"nombre": "Pichanga grande", "precio": "9000", "detalle": "", "activo": "on",
            "recetas-TOTAL_FORMS": "0", "recetas-INITIAL_FORMS": "0", "recetas-MIN_NUM_FORMS": "0", "recetas-MAX_NUM_FORMS": "1000"}

    def test_el_formulario_de_producto_ofrece_las_categorias(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse("producto_crear")).content.decode()
        self.assertIn("Categoría (tipo de producto)", html)
        self.assertIn("— Sin categoría —", html)
        for c in (self.completos, self.combos, self.pichangas):
            self.assertIn(f'<option value="{c.pk}">{c.nombre}</option>', html)

    def test_crear_y_editar_un_producto_con_categoria(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("producto_crear"), {**self.BASE, "categoria": self.pichangas.pk})
        self.assertEqual(r.status_code, 302)
        p = Producto.objects.get(nombre="Pichanga grande")
        self.assertEqual(p.categoria, self.pichangas)
        self.client.post(reverse("producto_editar", args=[p.pk]), {**self.BASE, "categoria": self.completos.pk})
        p.refresh_from_db(); self.assertEqual(p.categoria, self.completos)
        self.client.post(reverse("producto_editar", args=[p.pk]), {**self.BASE, "categoria": ""})      # volver a «sin categoría»
        p.refresh_from_db(); self.assertIsNone(p.categoria)

    def test_una_categoria_inexistente_se_rechaza_en_el_formulario(self):
        self.client.force_login(self.admin)
        for malo in ("99999", "abc", "1; DROP TABLE x"):
            r = self.client.post(reverse("producto_crear"), {**self.BASE, "categoria": malo})
            self.assertEqual(r.status_code, 200, malo)
        self.assertFalse(Producto.objects.filter(nombre="Pichanga grande").exists())

    def test_los_formularios_que_no_envian_categoria_no_la_pierden(self):
        """Clientes antiguos (y las pruebas anteriores) no mandan el campo: no debe borrarse la categoría."""
        self.client.force_login(self.admin)
        datos = {k: v for k, v in self.BASE.items()} | {"nombre": "Completo italiano", "precio": "3300"}
        self.client.post(reverse("producto_editar", args=[self.prod.pk]), datos)
        self.prod.refresh_from_db()
        self.assertEqual(self.prod.precio, 3300)


class CambioRapidoTests(CategoriasBase):
    def _mover(self, producto, valor):
        self.client.force_login(self.admin)
        return self.client.post(reverse("producto_categoria", args=[producto.pk]), {"categoria": valor}, follow=True)

    def test_mover_un_producto_a_otra_categoria(self):
        r = self._mover(self.suelto, self.combos.pk)
        self.suelto.refresh_from_db()
        self.assertEqual(self.suelto.categoria, self.combos)
        self.assertContains(r, "ahora está en Combos")

    def test_mover_a_sin_categoria(self):
        self._mover(self.prod, "")
        self.prod.refresh_from_db(); self.assertIsNone(self.prod.categoria)

    def test_categoria_invalida_no_cambia_nada(self):
        for malo in ("99999", "abc", "-1", "1e3"):
            r = self._mover(self.prod, malo)
            self.assertContains(r, "Esa categoría no existe", msg_prefix=malo)
        self.prod.refresh_from_db(); self.assertEqual(self.prod.categoria, self.completos)

    def test_solo_el_administrador_puede_y_solo_por_post(self):
        url = reverse("producto_categoria", args=[self.prod.pk])
        self.client.force_login(self.garzon)
        self.assertEqual(self.client.post(url, {"categoria": ""}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.prod.refresh_from_db(); self.assertEqual(self.prod.categoria, self.completos)

    def test_producto_inexistente(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(reverse("producto_categoria", args=[99999]), {"categoria": ""}).status_code, 404)


class CrudDeCategoriasTests(CategoriasBase):
    def _post(self, url, **datos):
        self.client.force_login(self.admin)
        return self.client.post(url, datos)

    def test_crear_editar_y_eliminar(self):
        r = self._post(reverse("categoria_crear"), nombre="Sándwiches", orden="6")
        self.assertEqual(r.status_code, 302)
        c = Categoria.objects.get(nombre="Sándwiches"); self.assertEqual(c.orden, 6)
        self._post(reverse("categoria_editar", args=[c.pk]), nombre="Sándwiches y más", orden="4")
        c.refresh_from_db(); self.assertEqual((c.nombre, c.orden), ("Sándwiches y más", 4))
        self._post(reverse("categoria_eliminar", args=[c.pk]))
        self.assertFalse(Categoria.objects.filter(pk=c.pk).exists())

    def test_nombre_unico_sin_importar_mayusculas_ni_espacios_extra(self):
        for repetido in ("completos", "COMPLETOS", "  Completos  "):
            r = self._post(reverse("categoria_crear"), nombre=repetido, orden="1")
            self.assertEqual(r.status_code, 200, repetido)
            self.assertContains(r, "Ya existe una categoría con ese nombre")
        self.assertEqual(Categoria.objects.filter(nombre__iexact="completos").count(), 1)

    def test_el_nombre_se_normaliza_y_no_puede_estar_vacio(self):
        self._post(reverse("categoria_crear"), nombre="  Platos   fuertes ", orden="7")
        self.assertTrue(Categoria.objects.filter(nombre="Platos fuertes").exists())
        for malo in ("", "   ", "x" * 41):
            self.assertEqual(self._post(reverse("categoria_crear"), nombre=malo, orden="1").status_code, 200, repr(malo))

    def test_el_orden_solo_acepta_enteros_de_0_a_99(self):
        for malo in ("abc", "-1", "100", "1e1", "2,5", "$3", "", " "):
            self.assertEqual(self._post(reverse("categoria_crear"), nombre="Otra", orden=malo).status_code, 200, repr(malo))
        self.assertFalse(Categoria.objects.filter(nombre="Otra").exists())
        self.assertEqual(self._post(reverse("categoria_crear"), nombre="Otra", orden="0").status_code, 302)

    def test_editar_sin_cambiar_el_nombre_no_choca_consigo_misma(self):
        r = self._post(reverse("categoria_editar", args=[self.completos.pk]), nombre="Completos", orden="5")
        self.assertEqual(r.status_code, 302)

    def test_eliminar_una_categoria_no_borra_sus_productos(self):
        self._post(reverse("categoria_eliminar", args=[self.completos.pk]))
        self.prod.refresh_from_db(); self.inactivo.refresh_from_db()
        self.assertEqual((self.prod.categoria, self.inactivo.categoria), (None, None))
        self.assertTrue(Producto.objects.filter(pk=self.prod.pk).exists())

    def test_la_confirmacion_de_borrado_explica_que_pasa_con_los_productos(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse("categoria_eliminar", args=[self.completos.pk])).content.decode()
        self.assertIn("Los 2 productos de esta categoría no se eliminan: quedan «Sin categoría»", html)
        html = self.client.get(reverse("categoria_eliminar", args=[self.pichangas.pk])).content.decode()
        self.assertIn("Esta categoría no tiene productos", html)

    def test_solo_el_administrador(self):
        for usuario in (self.garzon, self.cocina, self.cajero):
            self.client.force_login(usuario)
            for url in (reverse("categoria_crear"), reverse("categoria_editar", args=[self.completos.pk]), reverse("categoria_eliminar", args=[self.completos.pk])):
                self.assertEqual(self.client.get(url).status_code, 403, (usuario.rol, url))
        self.assertTrue(Categoria.objects.filter(pk=self.completos.pk).exists())


class PantallaDelGarzonTests(CategoriasBase):
    def _datos(self):
        self.client.force_login(self.garzon)
        html = self.client.get(reverse("garzon")).content.decode()
        return html, json.loads(html.split('id="datos-productos" type="application/json">')[1].split("</script>")[0])

    def test_los_productos_llegan_con_su_categoria_y_en_orden(self):
        html, datos = self._datos()
        self.assertEqual([(p["categoria"], p["nombre"]) for p in datos],
                         [("Completos", "Completo italiano"), ("Combos", "Combo 2"), ("", "Bebida")])   # sin categoría al final
        self.assertIn('id="filtro-categorias"', html)

    def test_los_inactivos_no_aparecen_y_el_orden_de_categorias_se_respeta(self):
        self.combos.orden = 0; self.combos.save()
        _, datos = self._datos()
        self.assertNotIn("Completo viejo", [p["nombre"] for p in datos])
        self.assertEqual([p["categoria"] for p in datos], ["Combos", "Completos", ""])

    def test_dentro_de_una_categoria_van_por_nombre(self):
        Producto.objects.create(nombre="Completo as", precio=2800, categoria=self.completos)
        _, datos = self._datos()
        self.assertEqual([p["nombre"] for p in datos if p["categoria"] == "Completos"], ["Completo as", "Completo italiano"])

    def test_nombres_hostiles_de_categoria_viajan_escapados_en_el_json(self):
        xss = '</script><img src=x onerror=alert("XSS-7731")>'
        self.completos.nombre = xss; self.completos.save()
        html, datos = self._datos()
        bloque = html.split('id="datos-productos" type="application/json">')[1].split("</script>")[0]
        self.assertNotIn("<", bloque)                                                    # json_script escapa < > &
        self.assertEqual(datos[0]["categoria"], xss)


class DatosDeEjemploTests(CategoriasBase):
    def test_cargar_datos_deja_las_categorias_y_asigna_los_productos(self):
        Producto.objects.all().delete(); Categoria.objects.all().delete()
        call_command("cargar_datos", stdout=StringIO())
        nombres = list(Categoria.objects.values_list("nombre", flat=True))
        self.assertEqual(nombres, ["Completos", "Combos", "Pichangas", "Porciones", "Milanesas", "Sándwiches"])
        por = {p.nombre: (p.categoria.nombre if p.categoria_id else None) for p in Producto.objects.all()}
        self.assertEqual((por["Completo italiano"], por["Combo 2"], por["Hamburguesa"], por["Papas fritas"], por["Bebida"]),
                         ("Completos", "Combos", "Sándwiches", "Porciones", None))
