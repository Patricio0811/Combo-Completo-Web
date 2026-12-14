from django.apps import AppConfig


class SistemaConfig(AppConfig):
    name = 'sistema'

    def ready(self):
        from . import acceso  # noqa: F401  (registra el receptor de user_login_failed)
