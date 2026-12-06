"""Datos de ejemplo para probar el sistema: usuarios por rol, productos, insumos y recetas."""
from decimal import Decimal

from django.core.management.base import BaseCommand

<<<<<<< HEAD
from sistema.models import Categoria, ComponenteCombo, IngredienteOpcion, OpcionPersonalizada, Agregado, Insumo, Producto, Receta, RecetaAgregado, Usuario
=======
from sistema.models import ComponenteCombo, IngredienteOpcion, OpcionPersonalizada, Agregado, Insumo, Producto, Receta, RecetaAgregado, Usuario
>>>>>>> f62b991b2b055fb2647a41e9f1201f77d3019a1f

USUARIOS = [("cocina", "Cocina de prueba"), ("admin", "Administrador de prueba")]
INSUMOS = {"Pan de completo": ("un", 100, 20), "Vienesa": ("un", 100, 20), "Palta": ("kg", 8, 2),
           "Tomate": ("kg", 8, 2), "Mayonesa": ("kg", 5, 1), "Pan de hamburguesa": ("un", 60, 15),
           "Carne de hamburguesa": ("un", 60, 15), "Papas": ("kg", 25, 5), "Bebida 350 cc": ("un", 80, 20),
           "Salsa de ají": ("kg", 3, 0.5), "Salsa de queso": ("kg", 3, 0.5)}
PRODUCTOS = {  # nombre: (precio, detalle, insumos por unidad vendida)
    "Completo italiano": (3200, "Pan de completo, vienesa, palta, tomate y mayonesa.",
                          {"Pan de completo": 1, "Vienesa": 1, "Palta": "0.05", "Tomate": "0.04", "Mayonesa": "0.02"}),
    "Completo as": (2800, "Pan de completo, vienesa y mayonesa.", {"Pan de completo": 1, "Vienesa": 1, "Mayonesa": "0.02"}),
    "Hamburguesa": (4500, "Pan de hamburguesa, carne y tomate.",
                    {"Pan de hamburguesa": 1, "Carne de hamburguesa": 1, "Tomate": "0.03"}),
    "Papas fritas": (2500, "Porción de papas fritas.", {"Papas": "0.25"}),
    "Bebida": (1500, "Bebida de 350 cc.", {"Bebida 350 cc": 1})}
AGREGADOS = {
    "Salsa de ají": (500, {"Salsa de ají": "0.03"}),
    "Salsa de queso": (700, {"Salsa de queso": "0.04"}),
    "Más papas": (1200, {"Papas": "0.15"}),
}


class Command(BaseCommand):
    help = "Crea usuarios, productos, insumos y recetas de ejemplo (solo para desarrollo)."

    def handle(self, *args, **opts):
        for user, nombre in USUARIOS:
            u, nuevo = Usuario.objects.get_or_create(username=user, defaults={"first_name": nombre, "rol": user})
            if nuevo:
                u.set_password(user)  # clave de desarrollo = nombre de usuario; cámbiala antes de usar en el local
                u.is_staff = u.is_superuser = user == "admin"
                u.save()
        insumos = {}
        for nombre, (unidad, stock, minimo) in INSUMOS.items():
            insumos[nombre], _ = Insumo.objects.get_or_create(
                nombre=nombre, defaults={"unidad": unidad, "stock_actual": stock, "stock_minimo": minimo})
        for nombre, (precio, detalle, receta) in PRODUCTOS.items():
            prod, _ = Producto.objects.get_or_create(nombre=nombre, defaults={"precio": precio, "detalle": detalle})
            if not prod.detalle:
                Producto.objects.filter(pk=prod.pk).update(detalle=detalle)
            for ins, cant in receta.items():
                Receta.objects.get_or_create(producto=prod, insumo=insumos[ins],
                                             defaults={"cantidad_por_unidad": Decimal(str(cant))})
        # Combo de ejemplo: 2 completos a elección; cada uno se personaliza por separado al tomar el pedido.
        combo, _ = Producto.objects.get_or_create(nombre="Combo 2", defaults={
            "precio": 5500, "detalle": "2 completos a elección (italiano o as)."})
        grupo, _ = ComponenteCombo.objects.get_or_create(combo=combo, nombre="Completo", defaults={"cantidad": 2})
        grupo.opciones.set(Producto.objects.filter(nombre__in=("Completo italiano", "Completo as")))
        # Combo con un producto PERSONALIZADO (creado dentro del combo, sin registrarlo en el menú): el garzón puede
        # quitarle la palta o el tomate al pedirlo.
        churrasco, _ = Producto.objects.get_or_create(nombre="Combo Churrasco", defaults={
            "precio": 6500, "detalle": "Churrasco italiano (o hamburguesa) más una bebida."})
        plato, _ = ComponenteCombo.objects.get_or_create(combo=churrasco, nombre="Plato", defaults={"cantidad": 1})
        plato.opciones.set(Producto.objects.filter(nombre="Hamburguesa"))
        opcion, creada = OpcionPersonalizada.objects.get_or_create(
            componente=plato, nombre="Churrasco italiano", defaults={"detalle": "Churrasco con palta, tomate y mayonesa."})
        if creada:
            for insumo, cantidad in (("Pan de hamburguesa", "1"), ("Carne de hamburguesa", "1"), ("Palta", "0.05"),
                                     ("Tomate", "0.04"), ("Mayonesa", "0.02")):
                IngredienteOpcion.objects.create(opcion=opcion, insumo=insumos[insumo], cantidad_por_unidad=Decimal(cantidad))
        bebida_grupo, _ = ComponenteCombo.objects.get_or_create(combo=churrasco, nombre="Bebida", defaults={"cantidad": 1})
        bebida_grupo.opciones.set(Producto.objects.filter(nombre="Bebida"))
        for nombre, (precio, receta) in AGREGADOS.items():
            extra, _ = Agregado.objects.get_or_create(nombre=nombre, defaults={"precio": precio})
            for ins, cant in receta.items():
                RecetaAgregado.objects.get_or_create(agregado=extra, insumo=insumos[ins],
                                                     defaults={"cantidad_por_unidad": Decimal(str(cant))})
        # Categorías (tipos de producto) y asignación de los productos de ejemplo.
        categorias = {n: Categoria.objects.get_or_create(nombre=n, defaults={"orden": i})[0]
                      for i, n in enumerate(("Completos", "Combos", "Pichangas", "Porciones", "Milanesas", "Sándwiches"), start=1)}
        for nombre, categoria in (("Completo italiano", "Completos"), ("Completo as", "Completos"), ("Combo 2", "Combos"),
                                  ("Combo Churrasco", "Combos"), ("Hamburguesa", "Sándwiches"), ("Papas fritas", "Porciones")):
            Producto.objects.filter(nombre=nombre, categoria__isnull=True).update(categoria=categorias[categoria])
        self.stdout.write(self.style.SUCCESS("Listo. Usuarios, categorías, productos, agregados, insumos y recetas de ejemplo."))
