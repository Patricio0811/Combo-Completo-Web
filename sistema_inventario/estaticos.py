"""Archivos estáticos con versión en la URL (garzon.js?v=1765079293)."""
import os

from django.conf import settings
from django.contrib.staticfiles import finders
from whitenoise.storage import CompressedStaticFilesStorage


class EstaticosConVersion(CompressedStaticFilesStorage):
    """Al cambiar un archivo cambia su URL: el navegador no sigue usando una copia antigua del JS o del CSS."""

    def url(self, name):
        url = super().url(name)
        ruta = finders.find(name) if settings.DEBUG else self.path(name)
        if name and ruta and os.path.isfile(ruta):
            url += f"?v={int(os.path.getmtime(ruta))}"
        return url
