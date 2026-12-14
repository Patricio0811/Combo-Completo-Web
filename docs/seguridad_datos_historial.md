# datos.json en el historial de Git (hallazgo H-07)

## Qué pasó

El commit `89bd885` («Datos para la base de datos») subió `datos.json`, un volcado de la base con los
usuarios del sistema: nombres, **hashes de contraseña** y una sesión. El commit `4974ef4` lo quitó del
árbol de trabajo, pero sigue en el historial público del repositorio: cualquiera puede recuperarlo con

```
git show 89bd885:datos.json
```

Con los hashes, un atacante puede intentar adivinar las contraseñas sin conexión (sin pasar por el límite
de intentos del login), y la sesión podría seguir siendo válida.

## Lo que ya está en el código

- `.gitignore` impide volver a versionar volcados, bases, respaldos, claves y archivos `.env`.
- La prueba S-07 (`sistema/test_eva4.py`) falla si alguno de esos archivos vuelve a quedar versionado.

## Lo que debe hacer el equipo (acción manual, en este orden)

1. **Cambiar las contraseñas** de todos los usuarios que aparecían en `datos.json`, en la web en
   producción (panel de administración o `python manage.py changepassword USUARIO` en la consola de Render).
   Esto deja sin valor los hashes filtrados y es lo que realmente elimina el riesgo.
2. **Cerrar todas las sesiones** en producción:
   `python manage.py shell -c "from django.contrib.sessions.models import Session; Session.objects.all().delete()"`.
3. (Opcional) **Limpiar el historial** con `git filter-repo --path datos.json --invert-paths` y un
   `git push --force`. Reescribe los commits de `main`: todos los integrantes deben volver a clonar el
   repositorio después, y conviene hacerlo fuera de horario porque Render vuelve a desplegar.
