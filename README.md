# El Combo Completo

[![Pruebas](https://github.com/Patricio0811/Combo-Completo-Web/actions/workflows/pruebas.yml/badge.svg)](https://github.com/Patricio0811/Combo-Completo-Web/actions/workflows/pruebas.yml)

Sistema web para un local de comida rápida, hecho con Django: toma de pedidos, cocina, caja, inventario, reportes y auditoría.

- **Pedidos** para retiro o domicilio, con productos, combos y agregados personalizables.
- **Cocina** con comandas que se actualizan solas cada 2 segundos.
- **Inventario por ingrediente:** cada venta descuenta los insumos de la receta, y no se puede vender sin stock suficiente.
- **Caja** con pagos en efectivo, tarjeta o transferencia, y cierre con diferencia.
- **Acceso por rol** y cifrado del teléfono y la dirección de los clientes.

**Tecnologías:** Python, Django 5.2, SQLite o PostgreSQL, JavaScript sin frameworks, WhiteNoise y Gunicorn.

![Toma de un pedido con un combo personalizado](docs/capturas/pedidos.png)

| Cocina | Caja |
|---|---|
| ![Comandas en cocina](docs/capturas/cocina.png) | ![Cobro y cierre de caja](docs/capturas/caja.png) |
| **Inventario** | **Reportes** |
| ![Stock por insumo con alertas](docs/capturas/inventario.png) | ![Ventas por canal y medio de pago](docs/capturas/reportes.png) |

Las capturas usan datos ficticios.

## Contenido

[Instalación](#instalación) · [Usuarios de prueba](#usuarios-de-prueba) · [Pantallas por rol](#pantallas-por-rol) · [Configuración](#configuración) · [Cómo funciona el menú](docs/menu.md) · [Pruebas](#pruebas-automáticas) · [Despliegue](#despliegue-en-la-nube-render) · [Si algo falla](#si-algo-falla) · [Estructura](#estructura-del-proyecto)

## Instalación

Necesitas Python 3.12 o superior y Git. PostgreSQL 14 o superior es opcional.

### Rápida, con SQLite

No hace falta un archivo `.env`.

```powershell
git clone https://github.com/Patricio0811/Combo-Completo-Web.git
cd Combo-Completo-Web
python -m venv venv
venv\Scripts\activate            # en Linux/Mac: source venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py cargar_datos    # usuarios, productos, insumos y recetas de ejemplo
python manage.py runserver
```

Abre http://127.0.0.1:8000

### Con PostgreSQL

1. Crea la base vacía (en `psql` o pgAdmin): `CREATE DATABASE combo;`
2. Copia `.env.example` como `.env`, quita el `#` de `DATABASE_URL` y completa la conexión:
   ```
   DATABASE_URL=postgres://postgres:TU_CLAVE@localhost:5432/combo
   ```
3. Ejecuta `migrate`, `cargar_datos` y `runserver` como arriba.

Los datos no pasan de una base a la otra: al cambiar de SQLite a PostgreSQL empiezas con la base vacía.

## Usuarios de prueba

`cargar_datos` crea dos usuarios cuya clave es igual al nombre:

| Usuario | Clave | Rol |
|---|---|---|
| `cocina` | `cocina` | Personal de cocina |
| `admin` | `admin` | Administrador |

No hay registro público: el administrador crea las demás cuentas (garzón, cajero) en `/admin/`. Para dar acceso de solo lectura al listado de usuarios y roles, crea la cuenta y luego edítala: asigna el rol **Consulta de usuarios**, marca **Personal del staff**, deja desmarcado **Superusuario** y asígnale únicamente los permisos «Can view user» y «Can view group» (Ver usuario y Ver grupo). No le asignes permisos de modificación ni otros permisos.
**Cambia estas claves antes de la demo o de usar el sistema en el local.**

## Pantallas por rol

| Rol | Pantalla | Qué hace |
|---|---|---|
| Garzón (o administrador) | `/garzon/` | Pedido en una pantalla: canal obligatorio (Retiro o Domicilio) → datos → productos y agregados opcionales. Retiro pide el nombre de quien retira; Domicilio pide nombre, teléfono, dirección y costo de envío; la casilla «Sumar la carrera al total» decide si el envío se cobra dentro del pedido. Aviso de "pedido listo" |
| Cocina | `/cocina/` | Comandas por hora de llegada, se actualiza cada 2 s. «Ver detalle» amplía la comanda y muestra qué contiene cada producto y los insumos que usa |
| Cajero | `/caja/` | Cobro por medio de pago y cierre de caja. «Agregar productos» suma productos o agregados a un pedido de las últimas 24 horas (aunque ya esté pagado): sube el total, descuenta el inventario y avisa a la cocina |
| Administrador | `/productos/` | CRUD de productos: nombre, precio, detalle (qué contiene) y receta (insumos del inventario que se descuentan al vender) |
| Administrador | `/productos/` → Categorías | Crear, renombrar, ordenar y eliminar categorías del menú |
| Administrador | `/productos/` → Agregados | CRUD de agregados con precio y receta; el stock se descuenta al venderlos |
| Administrador | `/inventario/` | Stock, alertas, entradas, ajustes y CRUD de insumos |
| Administrador | `/reportes/` | Ventas por período, canal, día y medio de pago; ticket promedio; más vendidos |
| Administrador | `/auditoria/` | Registro de anulaciones, ajustes y diferencias de caja |
| Administrador | `/respaldo/` | Descarga una exportación cifrada de los datos de la aplicación o un informe legible de pedidos, pagos y existencias; no copia el sitio |
| Consulta de usuarios | `/admin/` | Solo lectura de usuarios y grupos/roles de Django |
| Administrador | `/admin/` | Usuarios y roles |

El administrador puede entrar a todas las pantallas. En `/respaldo/` puede descargar una exportación cifrada `.ccbk` de los registros de la aplicación o un informe legible `.txt` de pedidos, pagos y existencias. Ninguno incluye código ni archivos del sitio; el informe no contiene usuarios ni datos personales de clientes y no sirve para restaurar datos. La exportación cifrada incluye datos personales y hashes de contraseñas: conserva la clave de cifrado y guarda el archivo fuera del servidor.

## Guía rápida para probar (demo)

1. Entra como `admin` (o como garzón, si lo creas en `/admin/`), crea un pedido: elige Retiro (nombre de quien retira) o Domicilio (datos del cliente y costo de envío) y agrega 2 productos.
2. Entra como `cocina`, abre «Ver detalle» en la comanda y pásala a "En preparación" y luego a "Lista".
3. Vuelve a la pantalla de pedidos: aparece el aviso de pedido listo; márcalo como entregado.
4. Entra a `/caja/` (como `admin` o como cajero), registra el pago del pedido y haz el cierre de caja.
5. Entra como `admin`:
   - `/productos/`: crea un producto con su detalle y sus insumos; edítalo o elimínalo.
   - `/inventario/`: revisa que el stock bajó; registra una entrada o un ajuste.
   - `/reportes/`: revisa las ventas del día.
   - `/auditoria/`: revisa los registros.
6. Prueba que la cocina no puede entrar a `/reportes/` (debe mostrar "sin permiso").

## Configuración

Las variables se leen del archivo `.env` (no se sube a Git) o del panel del servidor.

| Variable | Para qué sirve | Local | Producción |
|---|---|---|---|
| `DJANGO_DEBUG` | Modo desarrollo | `True` | `False` |
| `DJANGO_SECRET_KEY` | Clave secreta de Django | opcional | **obligatoria** |
| `DJANGO_ALLOWED_HOSTS` | Dominios permitidos | `localhost,127.0.0.1` | dominio de la app |
| `DATABASE_URL` | Conexión a PostgreSQL | sin definir = SQLite (no la dejes vacía) | **necesaria** |
| `FIELD_ENCRYPTION_KEY` | Cifra teléfono y dirección de clientes, y los respaldos | opcional | **defínela y no la pierdas** |
| `CSRF_TRUSTED_ORIGINS` | URL pública con https | vacía | `https://tu-app.onrender.com` |
| `DJANGO_SECRET_KEY_ANTERIORES` | Claves secretas antiguas, para leer datos cifrados con ellas | sin definir | solo si cambió la clave |

Para generar una `FIELD_ENCRYPTION_KEY`:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Para cambiarla sin perder datos, escribe la nueva y la antigua separadas por coma (la nueva primero) y ejecuta `python manage.py reencriptar_clientes`. Conserva la antigua mientras tengas respaldos hechos con ella.

## Pruebas automáticas

```powershell
python manage.py test                           # todas (menos de un minuto)
python manage.py test sistema.test_seguridad    # solo un módulo
```

GitHub Actions las ejecuta con SQLite y con PostgreSQL en cada pull request y en cada cambio a `main`.

Para correrlas contra PostgreSQL, define `DATABASE_URL` en `.env`; el usuario de la base necesita permiso `CREATEDB`.

## Estilo y validaciones del front end

- **Botones:** un solo estilo en todo el sistema. Rojo lleno = acción principal, borde oscuro = acción normal, borde rojo = acción riesgosa (anular, eliminar, ajustar stock). Los colores y medidas están en `sistema/static/sistema/app.css`.
- **Campos numéricos:** en montos de pago, cierre de caja, precios y cantidades de inventario y de recetas solo se aceptan números. `sistema/static/sistema/validacion.js` borra letras y símbolos mientras se escribe (se activa con `data-tipo="entero"`, `"decimal"` o `"telefono"` en el `<input>`).
- **Validación en el servidor:** `services.leer_entero()` / `leer_decimal()` y `forms.py` repiten la revisión y rechazan letras, símbolos, negativos, `NaN`, notación científica (`1e3`) y números de más de 9 dígitos. Los montos son enteros en pesos (`3500`, no `3.500`); las cantidades admiten coma decimal. El stock guarda hasta 3 decimales (`0,125`); con punto solo se aceptan 2, para no confundir `1.500` con mil quinientos.

## Seguridad (inyección SQL, XSS y CSRF)

`sistema/test_seguridad.py` ataca la aplicación con payloads reales y comprueba que no tengan efecto:

- **CSRF:** todos los POST (formularios y APIs de JavaScript) rechazan la petición sin token (403) y no cambian datos; ninguna acción que modifica datos responde a GET; el login y el logout también exigen token.
- **XSS:** datos hostiles (`<script>`, `"><img onerror>`, `</script>` dentro del JSON, etc.) guardados en productos, insumos, pedidos, observaciones, auditoría y nombres de usuario salen siempre escapados en todas las pantallas. Un analizador de HTML verifica que el payload no se vuelva activo. El JavaScript inserta datos solo con `textContent`.
- **Inyección SQL:** payloads clásicos en parámetros GET, campos POST, ids y el cuerpo JSON no filtran datos, no borran tablas y no producen errores 500. El código no usa SQL crudo (`.raw`, `.extra`, `cursor`); una prueba lo vigila.
- **Otros:** cabecera anti-clickjacking, `nosniff`, redirección abierta en el login y que un garzón no pueda entregar pedidos de otro.

Para probarlo: `python manage.py test sistema.test_seguridad`.

## Despliegue en la nube (Render)

1. Crea una base **PostgreSQL** en Render y copia su *Internal Database URL*.
2. Crea un **Web Service** conectado al repositorio de GitHub:
   - Build command: `./build.sh`
   - Start command: `gunicorn sistema_inventario.wsgi`
3. Define las variables de entorno: `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` (el dominio de Render), `DATABASE_URL`, `FIELD_ENCRYPTION_KEY` y `CSRF_TRUSTED_ORIGINS` (`https://...onrender.com`).
4. Con la primera publicación, abre la Shell del servicio y ejecuta `python manage.py cargar_datos` para tener usuarios y productos de ejemplo. Luego cambia las claves.

Antes de publicar, revisa la configuración con `DJANGO_DEBUG=False` y `python manage.py check --deploy`.

## Si algo falla

| Problema | Solución |
|---|---|
| `ModuleNotFoundError` | Activa el entorno virtual y ejecuta `pip install -r requirements.txt` |
| `settings.DATABASES is improperly configured` | `DATABASE_URL` está definida pero vacía. Borra o comenta esa línea del `.env` |
| `password authentication failed` | Revisa usuario y clave en `DATABASE_URL` |
| `database "combo" does not exist` | Crea la base con `CREATE DATABASE combo;` |
| `connection refused` | PostgreSQL no está encendido; inicia el servicio |
| Error por usuario o tabla al migrar una base antigua | Borra `db.sqlite3` (o recrea la base): el proyecto usa un modelo de usuario propio (`sistema.Usuario`) |
| Teléfono o dirección de un cliente aparece como «[dato cifrado con otra clave…]» (antes: error `InvalidToken`) | Esos datos se cifraron con otra clave (por ejemplo, cambió `SECRET_KEY`). El sistema ya no se cae. Para recuperarlos, define `DJANGO_SECRET_KEY_ANTERIORES` con la clave antigua y ejecuta `python manage.py reencriptar_clientes`. Si eran datos de prueba, bórralos en `/admin/`. Para que no vuelva a pasar, define una `FIELD_ENCRYPTION_KEY` fija |

## Estructura del proyecto

```
sistema_inventario/     configuración (settings, urls, wsgi)
sistema/
  models.py             modelos (Usuario, Producto, Insumo, Pedido y subtipos, Pago, etc.)
  services.py           reglas de negocio (crear pedido, descontar stock, pagos, cierre de caja)
  views.py              pantallas por rol, API de pedidos y comandas, reportes
  views_crud.py         CRUD de productos, categorías, agregados e insumos
  forms.py              formularios y validaciones (los de agregados, en forms_agregados.py)
  permisos.py           control de acceso por rol
  campos.py             campo de texto cifrado
  respaldo.py           respaldo cifrado de los datos
  management/commands/  cargar_datos y reencriptar_clientes
  templates/ static/    front end
  tests.py, test_*.py   pruebas automáticas
docs/                   capturas y guía del menú
build.sh                instalación y migraciones en Render
```
