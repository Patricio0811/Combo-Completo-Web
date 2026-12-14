"""Demostración contra el servidor en marcha (Evaluación 4, Ingeniería de Software).

1. Fuerza bruta (S-01): envía N claves incorrectas al login y luego la correcta.
2. Cabeceras de seguridad (S-02): revisa las cabeceras de la pantalla de ingreso.

Uso (con el servidor corriendo en otra terminal):
    python scripts/demo_eva4.py
    python scripts/demo_eva4.py --usuario cocina --clave cocina --intentos 12 --url http://127.0.0.1:8000

Antes de repetir la demostración en la versión corregida, espera 15 minutos o reinicia la base:
el bloqueo es por usuario e IP y queda registrado.
"""
import argparse
import http.cookiejar
import urllib.error
import urllib.parse
import urllib.request


class SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def abrir(cliente, url, datos=None):
    cuerpo = urllib.parse.urlencode(datos).encode() if datos else None
    peticion = urllib.request.Request(url, data=cuerpo, headers={"Referer": url})
    try:
        r = cliente.open(peticion, timeout=10)
    except urllib.error.HTTPError as e:
        r = e
    return r.status if hasattr(r, "status") else r.code, r.headers, r.read().decode(errors="replace")


def token(jar):
    return next((c.value for c in jar if c.name == "csrftoken"), "")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--usuario", default="cocina")
    p.add_argument("--clave", default="cocina")
    p.add_argument("--intentos", type=int, default=12)
    a = p.parse_args()
    login = a.url.rstrip("/") + "/ingresar/"

    jar = http.cookiejar.CookieJar()
    cliente = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), SinRedireccion())

    print(f"== 1. Fuerza bruta contra {login} (usuario «{a.usuario}»)")
    estado, cabeceras, _ = abrir(cliente, login)
    for i in range(1, a.intentos + 1):
        estado, _, _ = abrir(cliente, login, {"csrfmiddlewaretoken": token(jar), "username": a.usuario, "password": f"mala-{i}"})
        nota = "BLOQUEADO" if estado == 429 else "clave rechazada" if estado == 200 else ""
        print(f"   intento {i:2d} con clave incorrecta -> HTTP {estado} {nota}")
    estado, cab, _ = abrir(cliente, login, {"csrfmiddlewaretoken": token(jar), "username": a.usuario, "password": a.clave})
    entro = estado == 302 and any(c.name == "sessionid" for c in jar)
    print(f"   clave CORRECTA después de {a.intentos} intentos -> HTTP {estado}"
          + (f" (redirige a {cab.get('Location')})" if estado == 302 else ""))
    print("   RESULTADO:", "VULNERABLE: el atacante entra tras adivinar la clave" if entro
          else "PROTEGIDO: el login sigue bloqueado y no se inició sesión")

    print(f"\n== 2. Cabeceras de seguridad de {login}")
    _, cabeceras, _ = abrir(urllib.request.build_opener(SinRedireccion()), login)
    faltan = 0
    for nombre in ("Content-Security-Policy", "Permissions-Policy", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy"):
        valor = cabeceras.get(nombre)
        faltan += valor is None
        print(f"   {nombre:25s} {valor if valor else 'AUSENTE'}")
    print("   RESULTADO:", f"faltan {faltan} cabeceras" if faltan else "todas presentes")


if __name__ == "__main__":
    main()
