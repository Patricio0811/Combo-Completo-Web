"""Cabeceras de seguridad HTTP (hallazgo H-03; OWASP A05; ISO/IEC 27002 8.9, 8.26 y 8.28).

- Content-Security-Policy: solo se ejecuta JavaScript servido por el propio sitio (script-src 'self'),
  sin scripts ni manejadores en línea; ninguna otra página puede enmarcar el sistema.
  Los estilos en línea se permiten porque el gráfico de barras de Reportes los usa para el ancho.
- Permissions-Policy: el sistema no usa cámara, micrófono, ubicación ni pagos del navegador.
Django ya agrega X-Content-Type-Options, X-Frame-Options y Referrer-Policy; HSTS se activa en settings.py.
"""

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "connect-src 'self'",
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
PERMISOS = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


class CabecerasSeguridad:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        respuesta.headers.setdefault("Content-Security-Policy", CSP)
        respuesta.headers.setdefault("Permissions-Policy", PERMISOS)
        return respuesta
