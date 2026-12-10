from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.db import models

from .campos import TextoCifrado


class Usuario(AbstractUser):
    class Rol(models.TextChoices):
        GARZON = "garzon", "Garzón"
        COCINA = "cocina", "Personal de cocina"
        CAJERO = "cajero", "Cajero"
        ADMIN = "admin", "Administrador"
        CONSULTA = "consulta", "Consulta de usuarios"

    rol = models.CharField(max_length=10, choices=Rol.choices, default=Rol.GARZON)

    def tiene_rol(self, *roles):
        return self.is_superuser or self.rol == "admin" or self.rol in roles




class Cliente(models.Model):
    """Solo existe para pedidos a Domicilio. Teléfono y dirección van cifrados."""
    nombre = models.CharField(max_length=100)
    telefono = TextoCifrado()
    direccion = TextoCifrado()

    def __str__(self):
        return self.nombre


class Categoria(models.Model):
    """Tipo de producto (Completos, Combos, Pichangas…) para agrupar el menú, tanto en la lista de Productos
    como en la pantalla donde el garzón toma el pedido."""
    nombre = models.CharField(max_length=40, unique=True)
    orden = models.PositiveSmallIntegerField(default=0, help_text="Las categorías se muestran de menor a mayor.")

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name_plural = "categorías"

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    nombre = models.CharField(max_length=100)
    precio = models.DecimalField(max_digits=10, decimal_places=0)
    detalle = models.CharField("Detalle (qué contiene)", max_length=500, blank=True)
    activo = models.BooleanField(default=True)
    categoria = models.ForeignKey(Categoria, null=True, blank=True, on_delete=models.SET_NULL, related_name="productos")

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Insumo(models.Model):
    """El stock se controla por Insumo (ingrediente), no por Producto."""
    nombre = models.CharField(max_length=100)
    unidad = models.CharField(max_length=20, default="un")
    stock_actual = models.DecimalField(max_digits=13, decimal_places=3, default=0)
    stock_minimo = models.DecimalField(max_digits=13, decimal_places=3, default=0)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    def bajo_minimo(self):
        return self.stock_actual <= self.stock_minimo


class Receta(models.Model):
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name="recetas")
    insumo = models.ForeignKey(Insumo, on_delete=models.PROTECT, related_name="recetas")
    cantidad_por_unidad = models.DecimalField(max_digits=10, decimal_places=3)

    class Meta:
        unique_together = ("producto", "insumo")


class ComponenteCombo(models.Model):
    """Parte de un combo. Ejemplo: «Combo 2» = un componente «Completo» con cantidad 2 y, como opciones, los
    completos que se pueden elegir. Cada unidad (Completo 1, Completo 2…) se personaliza por separado."""
    combo = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name="componentes")
    nombre = models.CharField(max_length=60, default="Completo")
    cantidad = models.PositiveSmallIntegerField(default=1)
    opciones = models.ManyToManyField(Producto, related_name="opcion_en_combos")
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden", "pk"]

    def __str__(self):
        return f"{self.cantidad} × {self.nombre} ({self.combo})"


class OpcionPersonalizada(models.Model):
    """Producto que se puede elegir en un componente de combo y que se crea ahí mismo, sin registrarlo en el menú.
    Ejemplo: en el componente «Plato fuerte», la opción «Churrasco italiano» con sus ingredientes."""
    componente = models.ForeignKey(ComponenteCombo, on_delete=models.CASCADE, related_name="personalizadas")
    nombre = models.CharField(max_length=100)
    detalle = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.nombre


class IngredienteOpcion(models.Model):
    """Un ingrediente de una opción personalizada (insumo del inventario y cantidad por unidad)."""
    opcion = models.ForeignKey(OpcionPersonalizada, on_delete=models.CASCADE, related_name="ingredientes")
    insumo = models.ForeignKey(Insumo, on_delete=models.PROTECT, related_name="en_opciones")
    cantidad_por_unidad = models.DecimalField(max_digits=10, decimal_places=3)

    class Meta:
        unique_together = ("opcion", "insumo")
        ordering = ["pk"]


class Agregado(models.Model):
    """Extra que se suma a un pedido y consume insumos según su receta."""
    nombre = models.CharField(max_length=100)
    precio = models.DecimalField(max_digits=10, decimal_places=0)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class RecetaAgregado(models.Model):
    agregado = models.ForeignKey(Agregado, on_delete=models.CASCADE, related_name="recetas")
    insumo = models.ForeignKey(Insumo, on_delete=models.PROTECT, related_name="recetas_agregado")
    cantidad_por_unidad = models.DecimalField(max_digits=10, decimal_places=3)

    class Meta:
        unique_together = ("agregado", "insumo")


class Pedido(models.Model):
    """Clase base. El canal se resuelve por herencia (Local, Retiro, Domicilio)."""
    class Estado(models.TextChoices):
        ACTIVO = "activo", "En curso"
        LISTO = "listo", "Listo para entregar"
        ENTREGADO = "entregado", "Entregado"
        ANULADO = "anulado", "Anulado"

    fecha_hora = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ACTIVO)
    total = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    observaciones = models.CharField(max_length=200, blank=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, related_name="pedidos")

    class Meta:
        ordering = ["-fecha_hora"]

    @property
    def canal(self):
        if hasattr(self, "pedidolocal"):
            return "Local"
        if hasattr(self, "pedidoretiro"):
            return "Retiro"
        if hasattr(self, "pedidodomicilio"):
            return "Domicilio"
        return "—"

    @property
    def referencia(self):
        if hasattr(self, "pedidolocal"):
            return f"Mesa {self.pedidolocal.numero_mesa}"
        if hasattr(self, "pedidoretiro"):
            return self.pedidoretiro.nombre_retiro
        if hasattr(self, "pedidodomicilio"):
            return self.pedidodomicilio.cliente.nombre
        return ""

    def calcular_total(self):
        suma = sum((d.subtotal() for d in self.detalles.all()), Decimal(0))
        suma += sum((a.subtotal() for a in self.agregados.all()), Decimal(0))
        if hasattr(self, "pedidodomicilio"):
            if self.pedidodomicilio.sumar_envio:
                suma += self.pedidodomicilio.costo_envio
        return suma

    def sin_preparar(self):
        """La cocina todavía no empieza nada. Un pedido reabierto desde caja vuelve a «pendiente», pero lo anterior ya se preparó."""
        return (hasattr(self, "comanda") and self.comanda.estado == "pendiente"
                and not self.detalles.filter(listo=True).exists())

    def pagado(self):
        return sum((p.monto for p in self.pagos.all()), Decimal(0))

    def saldo(self):
        return self.total - self.pagado()

    def __str__(self):
        return f"Pedido #{self.pk}"


class PedidoLocal(Pedido):
    numero_mesa = models.PositiveIntegerField()


class PedidoRetiro(Pedido):
    nombre_retiro = models.CharField(max_length=100)


class PedidoDomicilio(Pedido):
    costo_envio = models.DecimalField(max_digits=10, decimal_places=0, default=0)
    sumar_envio = models.BooleanField(default=True)      # False: la carrera se anota, pero no entra en el total del pedido
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="pedidos")


class DetallePedido(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="detalles")  # composición
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT)
    cantidad = models.PositiveIntegerField()
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=0)
    # Ingredientes que se quitan en ESTA línea del pedido («completo sin palta»): no se descuentan del inventario.
    sin_insumos = models.ManyToManyField(Insumo, blank=True, related_name="quitado_en_detalles")
    agregado_en_caja = models.BooleanField(default=False)   # se sumó después de crear el pedido: la cocina lo ve como NUEVO
    listo = models.BooleanField(default=False)              # ya preparado cuando la comanda se reabrió: no se muestra otra vez

    def subtotal(self):
        return self.precio_unitario * self.cantidad


class DetalleComponente(models.Model):
    """Un componente concreto de un combo pedido (por ejemplo «Completo 2 de 2»): qué producto es y qué se le quitó."""
    detalle = models.ForeignKey(DetallePedido, on_delete=models.CASCADE, related_name="componentes")
    grupo = models.ForeignKey(ComponenteCombo, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    nombre_grupo = models.CharField(max_length=60)          # copia, para que el historial no cambie si se edita el combo
    posicion = models.PositiveSmallIntegerField()
    # Lo elegido es un producto registrado (producto) o una opción personalizada del combo (opcion); uno de los dos.
    producto = models.ForeignKey(Producto, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    opcion = models.ForeignKey(OpcionPersonalizada, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    nombre_elegido = models.CharField(max_length=100, blank=True)   # copia del nombre, para el historial
    sin_insumos = models.ManyToManyField(Insumo, blank=True, related_name="quitado_en_componentes")

    class Meta:
        ordering = ["grupo_id", "posicion", "pk"]


class DetalleAgregado(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="agregados")
    # Si se pidió para un producto en particular, apunta a esa línea; si es nulo, es un agregado suelto del pedido.
    detalle = models.ForeignKey(DetallePedido, null=True, blank=True, on_delete=models.CASCADE,
                                related_name="agregados_linea")
    # Si se pidió para un componente en particular de un combo (por ejemplo, solo el «Completo 2»).
    componente = models.ForeignKey(DetalleComponente, null=True, blank=True, on_delete=models.CASCADE,
                                   related_name="agregados_componente")
    agregado = models.ForeignKey(Agregado, on_delete=models.PROTECT)
    cantidad = models.PositiveIntegerField()
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=0)
    agregado_en_caja = models.BooleanField(default=False)   # igual que en DetallePedido
    listo = models.BooleanField(default=False)

    def subtotal(self):
        return self.precio_unitario * self.cantidad


class Comanda(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        EN_PREPARACION = "preparacion", "En preparación"
        LISTA = "lista", "Lista"

    pedido = models.OneToOneField(Pedido, on_delete=models.CASCADE, related_name="comanda")
    hora_llegada = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)

    class Meta:
        ordering = ["hora_llegada"]


class MovimientoInventario(models.Model):
    class Tipo(models.TextChoices):
        ENTRADA = "entrada", "Entrada"
        SALIDA = "salida", "Salida por venta"
        AJUSTE = "ajuste", "Ajuste manual"

    insumo = models.ForeignKey(Insumo, on_delete=models.CASCADE, related_name="movimientos")
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    cantidad = models.DecimalField(max_digits=13, decimal_places=3)
    fecha_hora = models.DateTimeField(auto_now_add=True)
    pedido = models.ForeignKey(Pedido, null=True, blank=True, on_delete=models.SET_NULL)


class AlertaStock(models.Model):
    insumo = models.ForeignKey(Insumo, on_delete=models.CASCADE, related_name="alertas")
    fecha_hora = models.DateTimeField(auto_now_add=True)
    atendida = models.BooleanField(default=False)

    class Meta:
        ordering = ["-fecha_hora"]


class CierreCaja(models.Model):
    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    fecha_hora = models.DateTimeField(auto_now_add=True)
    monto_esperado = models.DecimalField(max_digits=12, decimal_places=0)
    monto_contado = models.DecimalField(max_digits=12, decimal_places=0)
    diferencia = models.DecimalField(max_digits=12, decimal_places=0)
    desglose = models.JSONField(default=dict)

    class Meta:
        ordering = ["-fecha_hora"]


class Pago(models.Model):
    class Metodo(models.TextChoices):
        EFECTIVO = "efectivo", "Efectivo"
        TARJETA = "tarjeta", "Tarjeta"
        TRANSFERENCIA = "transferencia", "Transferencia"

    pedido = models.ForeignKey(Pedido, on_delete=models.PROTECT, related_name="pagos")
    monto = models.DecimalField(max_digits=12, decimal_places=0)
    metodo = models.CharField(max_length=14, choices=Metodo.choices)
    fecha_hora = models.DateTimeField(auto_now_add=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT)
    cierre = models.ForeignKey(CierreCaja, null=True, blank=True, on_delete=models.SET_NULL, related_name="pagos")


class RegistroAuditoria(models.Model):
    """En el diseño va en MongoDB; aquí se guarda en un JSONField de la misma base."""
    fecha_hora = models.DateTimeField(auto_now_add=True)
    usuario = models.ForeignKey(Usuario, null=True, on_delete=models.SET_NULL)
    accion = models.CharField(max_length=60)
    detalle = models.JSONField(default=dict)

    class Meta:
        ordering = ["-fecha_hora"]
