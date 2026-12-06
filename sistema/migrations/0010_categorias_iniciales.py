"""Crea las categorías iniciales y asigna los productos que ya existen cuando su nombre lo deja claro.
Lo que no calza con ninguna regla queda «sin categoría» y se asigna desde la ventana de Productos."""
import unicodedata

from django.db import migrations

CATEGORIAS = ["Completos", "Combos", "Pichangas", "Porciones", "Milanesas", "Sándwiches"]

# Orden de las reglas = prioridad. «Combo Churrasco» es un combo aunque diga churrasco.
REGLAS = [
    ("Combos", ("combo",)),
    ("Pichangas", ("pichanga",)),
    ("Milanesas", ("milanesa",)),
    ("Completos", ("completo",)),
    ("Sándwiches", ("sandwich", "sanguche", "churrasco", "lomito", "barros", "chacarero", "hamburguesa")),
    ("Porciones", ("porcion", "papas")),
]


def _plano(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def clasificar(nombre, es_combo=False):
    """Nombre de la categoría que le corresponde a un producto, o None si no está claro."""
    if es_combo:
        return "Combos"
    plano = _plano(nombre)
    for categoria, claves in REGLAS:
        if any(clave in plano for clave in claves):
            return categoria
    return None


def crear_y_asignar(apps, schema_editor):
    Categoria = apps.get_model("sistema", "Categoria")
    Producto = apps.get_model("sistema", "Producto")
    ComponenteCombo = apps.get_model("sistema", "ComponenteCombo")
    categorias = {nombre: Categoria.objects.get_or_create(nombre=nombre, defaults={"orden": i})[0]
                  for i, nombre in enumerate(CATEGORIAS, start=1)}
    combos = set(ComponenteCombo.objects.values_list("combo_id", flat=True))
    for producto in Producto.objects.filter(categoria__isnull=True):
        destino = clasificar(producto.nombre, producto.pk in combos)
        if destino:
            producto.categoria = categorias[destino]
            producto.save(update_fields=["categoria"])


class Migration(migrations.Migration):
    dependencies = [("sistema", "0009_categorias")]
    operations = [migrations.RunPython(crear_y_asignar, migrations.RunPython.noop)]
