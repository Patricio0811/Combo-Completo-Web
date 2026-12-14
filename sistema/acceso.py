"""Inicio de sesión con límite de intentos y registro de accesos fallidos (hallazgos H-01 y H-02).

- Cada intento fallido queda en RegistroAuditoria (acción «login_fallido») con el usuario y la IP,
  nunca con la contraseña (OWASP A09; ISO/IEC 27002 8.15 y 8.16).
- Antes de autenticar, LoginSeguro consulta esos registros: con 5 fallos del mismo usuario desde
  la misma IP, o 20 desde una IP, bloquea el ingreso durante 15 minutos y responde HTTP 429 sin
  evaluar la clave (OWASP A07; ISO/IEC 27002 8.5).
"""
import math
from datetime import timedelta

from django.contrib.auth import views as auth
from django.contrib.auth.signals import user_login_failed
from django.dispatch import receiver
from django.shortcuts import render
from django.utils import timezone

from .models import RegistroAuditoria

MAX_FALLOS_USUARIO = 5
MAX_FALLOS_IP = 20
BLOQUEO = timedelta(minutes=15)


def ip_cliente(request):
    """IP real del cliente. En Render la petición llega a través de un proxy que la informa en X-Forwarded-For."""
    reenviada = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (reenviada.split(",")[0].strip() if reenviada else request.META.get("REMOTE_ADDR", "")) or "desconocida"


def _usuario(texto):
    return str(texto or "").strip().lower()[:150]


@receiver(user_login_failed, dispatch_uid="auditar_login_fallido")
def auditar_login_fallido(sender, credentials, request=None, **kwargs):
    if request is None:
        return
    RegistroAuditoria.objects.create(usuario=None, accion="login_fallido",
                                     detalle={"usuario": _usuario(credentials.get("username")), "ip": ip_cliente(request)})


def segundos_de_bloqueo(usuario, ip):
    """0 si puede intentar; si no, los segundos que faltan para que termine el bloqueo."""
    desde = timezone.now() - BLOQUEO
    fallos = RegistroAuditoria.objects.filter(accion="login_fallido", fecha_hora__gte=desde, detalle__ip=ip)
    for qs, limite in ((fallos.filter(detalle__usuario=usuario), MAX_FALLOS_USUARIO), (fallos, MAX_FALLOS_IP)):
        fechas = list(qs.order_by("-fecha_hora").values_list("fecha_hora", flat=True)[:limite])
        if len(fechas) >= limite:
            restante = (fechas[-1] + BLOQUEO - timezone.now()).total_seconds()
            return max(1, math.ceil(restante))
    return 0


class LoginSeguro(auth.LoginView):
    template_name = "sistema/login.html"

    def post(self, request, *args, **kwargs):
        usuario, ip = _usuario(request.POST.get("username")), ip_cliente(request)
        espera = segundos_de_bloqueo(usuario, ip)
        if espera:
            RegistroAuditoria.objects.create(usuario=None, accion="login_bloqueado", detalle={"usuario": usuario, "ip": ip})
            r = render(request, "sistema/bloqueado.html", {"minutos": math.ceil(espera / 60)}, status=429)
            r["Retry-After"] = str(espera)
            return r
        return super().post(request, *args, **kwargs)
