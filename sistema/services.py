"""Reglas de negocio. Las vistas solo validan permisos y llaman a estas funciones."""
import re
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from .models import (
    Agregado, AlertaStock, CierreCaja, Cliente, Comanda, DetalleAgregado, DetallePedido, Insumo,
    MovimientoInventario, Pago, Pedido, PedidoDomicilio, PedidoLocal,
    PedidoRetiro, Producto, Receta, RecetaAgregado, RegistroAuditoria,
)

CANALES = ("local", "retiro", "domicilio")
MAX_CANTIDAD_AGREGADO = 99


class ErrorNegocio(Exception):
    pass


_ENTERO = re.compile(r"^\d{1,9}$")
_DECIMAL = re.compile(r"^\d{1,9}([.,]\d{1,2})?$")


def leer_entero(valor, campo="El valor"):
    """Dinero en pesos: solo dígitos. Rechaza letras, símbolos, negativos, 'NaN' y notación científica."""
    texto = str(valor if valor is not None else "").strip()
    if not _ENTERO.match(texto):
        raise ErrorNegocio(f"{campo}: escribe solo números enteros, sin letras, puntos ni símbolos.")
    return Decimal(texto)


def leer_decimal(valor, campo="El valor"):
    """Cantidades de insumos: dígitos y, opcionalmente, coma o punto con hasta 2 decimales."""
    texto = str(valor if valor is not None else "").strip()
    if not _DECIMAL.match(texto):
        raise ErrorNegocio(f"{campo}: escribe solo números (puedes usar coma para decimales), sin letras ni símbolos.")
    return Decimal(texto.replace(",", "."))


def auditar(usuario, accion, **detalle):
    RegistroAuditoria.objects.create(usuario=usuario, accion=accion, detalle=detalle)


def _leer_agregados(agregados):
    if not agregados:
        return []
    if not isinstance(agregados, (list, tuple)):
        raise ErrorNegocio("Datos de los agregados no válidos.")
    pedidos = {}
    for agregado in agregados:
        try:
            aid = str(agregado["agregado"]).strip()
            cantidad_txt = str(agregado["cantidad"]).strip()
        except (KeyError, TypeError):
            raise ErrorNegocio("Datos de los agregados no válidos.")
        if not _ENTERO.match(aid):
            raise ErrorNegocio("Hay un agregado no válido en el pedido.")
        if not _ENTERO.match(cantidad_txt):
            raise ErrorNegocio("Las cantidades de los agregados deben ser números enteros positivos.")
        cantidad = int(cantidad_txt)
        if cantidad == 0:
            continue
        pedidos[int(aid)] = pedidos.get(int(aid), 0) + cantidad
    if any(cantidad > MAX_CANTIDAD_AGREGADO for cantidad in pedidos.values()):
        raise ErrorNegocio(f"La cantidad máxima por agregado es {MAX_CANTIDAD_AGREGADO}.")
    return list(pedidos.items())


def _leer_items(items):
    """Cada línea trae producto y cantidad y, opcionalmente, «sin» (ingredientes que se quitan en esa línea)
    y «agregados» propios (cantidad por unidad), por ejemplo: un completo sin palta y con queso extra."""
    if not isinstance(items, (list, tuple)):
        raise ErrorNegocio("Datos del pedido no válidos.")
    lineas = []
    for i in items:
        cantidad = int(i["cantidad"])
        if cantidad <= 0:
            continue
        sin = i.get("sin") or []
        if not isinstance(sin, (list, tuple)):
            raise ErrorNegocio("Datos de los ingredientes que se quitan no válidos.")
        quitar = set()
        for x in sin:
            texto = str(x).strip()
            if not _ENTERO.match(texto):
                raise ErrorNegocio("Hay un ingrediente no válido en el pedido.")
            quitar.add(int(texto))
        lineas.append((int(i["producto"]), cantidad, quitar, _leer_agregados(i.get("agregados"))))
    return lineas


@transaction.atomic
def crear_pedido(usuario, canal, datos, items, observaciones="", agregados=None):
    """Guarda el pedido, la comanda y los descuentos de stock en una sola transacción."""
    if canal not in CANALES:
        raise ErrorNegocio("Debes elegir el canal de venta: Local, Retiro o Domicilio.")
    items = _leer_items(items)
    if not items:
        raise ErrorNegocio("El pedido no tiene productos.")
    agregados = _leer_agregados(agregados)
    ids_agregados = {a for a, _ in agregados} | {a for _, _, _, propios in items for a, _ in propios}
    extras = Agregado.objects.in_bulk(ids_agregados)
    for aid in ids_agregados:
        extra = extras.get(aid)
        if not extra or not extra.activo:
            raise ErrorNegocio("Hay un agregado que no existe o está inactivo.")
    base = {"usuario": usuario, "observaciones": (observaciones or "")[:200]}
    if canal == "local":
        mesa = str(datos.get("mesa", "")).strip()
        if not _ENTERO.match(mesa):
            raise ErrorNegocio("Indica el número de mesa.")
        pedido = PedidoLocal.objects.create(numero_mesa=int(mesa), **base)
    elif canal == "retiro":
        nombre = str(datos.get("nombre", "")).strip()
        if not nombre:
            raise ErrorNegocio("Indica el nombre de quien retira.")
        pedido = PedidoRetiro.objects.create(nombre_retiro=nombre[:100], **base)
    else:
        nombre, tel, dire = (str(datos.get(k, "")).strip() for k in ("nombre", "telefono", "direccion"))
        if not (nombre and tel and dire):
            raise ErrorNegocio("Para Domicilio indica nombre, teléfono y dirección.")
        envio = leer_entero(datos.get("envio") or "0", "Costo de envío")
        cliente = Cliente.objects.create(nombre=nombre[:100], telefono=tel, direccion=dire)
        pedido = PedidoDomicilio.objects.create(cliente=cliente, costo_envio=envio, **base)

    productos = Producto.objects.in_bulk([p for p, _, _, _ in items])
    for pid, cant, quitar, propios in items:
        prod = productos.get(pid)
        if not prod or not prod.activo:
            raise ErrorNegocio("Hay un producto que no existe o está inactivo.")
        ingredientes = {r.insumo_id for r in prod.recetas.all()}
        if not quitar <= ingredientes:
            raise ErrorNegocio(f"«{prod.nombre}» no lleva ese ingrediente: no se puede quitar.")
        detalle = DetallePedido.objects.create(pedido=pedido, producto=prod, cantidad=cant, precio_unitario=prod.precio)
        if quitar:
            detalle.sin_insumos.set(quitar)
        for aid, por_unidad in propios:      # los agregados de una línea se aplican a cada unidad de esa línea
            extra = extras[aid]
            DetalleAgregado.objects.create(pedido=pedido, detalle=detalle, agregado=extra,
                                           cantidad=por_unidad * cant, precio_unitario=extra.precio)
    for aid, cantidad in agregados:
        extra = extras[aid]
        DetalleAgregado.objects.create(
            pedido=pedido, agregado=extra, cantidad=cantidad, precio_unitario=extra.precio)
    pedido.total = pedido.calcular_total()
    pedido.save(update_fields=["total"])
    Comanda.objects.create(pedido=pedido)
    descontar_insumos(pedido.pk)
    return pedido


@transaction.atomic
def descontar_insumos(pedido_id):
    """Descuenta insumos de productos y agregados, sin permitir stock insuficiente."""
    pedido = Pedido.objects.get(pk=pedido_id)
    necesarios = {}
    for detalle in pedido.detalles.select_related("producto").prefetch_related("sin_insumos"):
        quitados = {i.pk for i in detalle.sin_insumos.all()}
        for receta in Receta.objects.filter(producto=detalle.producto):
            if receta.insumo_id in quitados:      # «sin palta»: ese insumo NO se descuenta del inventario
                continue
            necesarios[receta.insumo_id] = (
                necesarios.get(receta.insumo_id, Decimal(0)) + receta.cantidad_por_unidad * detalle.cantidad)
    for detalle in pedido.agregados.select_related("agregado"):
        for receta in RecetaAgregado.objects.filter(agregado=detalle.agregado):
            necesarios[receta.insumo_id] = (
                necesarios.get(receta.insumo_id, Decimal(0)) + receta.cantidad_por_unidad * detalle.cantidad)
    insumos = Insumo.objects.select_for_update().filter(pk__in=necesarios).order_by("pk")
    for insumo in insumos:
        cantidad = necesarios[insumo.pk]
        if insumo.stock_actual < cantidad:
            restante = format(insumo.stock_actual.normalize(), "f")
            requerida = format(cantidad.normalize(), "f")
            raise ErrorNegocio(
                f"No hay stock suficiente de «{insumo.nombre}»: quedan {restante} {insumo.unidad} "
                f"y el pedido necesita {requerida}.")
        insumo.stock_actual -= cantidad
        insumo.save(update_fields=["stock_actual"])
        MovimientoInventario.objects.create(
            insumo=insumo, tipo="salida", cantidad=cantidad, pedido=pedido)
        if insumo.bajo_minimo() and not insumo.alertas.filter(atendida=False).exists():
            AlertaStock.objects.create(insumo=insumo)


@transaction.atomic
def cambiar_estado_comanda(comanda, nuevo):
    validos = {"pendiente": ("preparacion",), "preparacion": ("lista",)}
    if nuevo not in validos.get(comanda.estado, ()):
        raise ErrorNegocio("Cambio de estado no permitido.")
    comanda.estado = nuevo
    comanda.save(update_fields=["estado"])
    if nuevo == "lista":
        Pedido.objects.filter(pk=comanda.pedido_id).update(estado="listo")


@transaction.atomic
def anular_pedido(pedido, usuario, motivo):
    if pedido.estado == "anulado":
        raise ErrorNegocio("El pedido ya estaba anulado.")
    if not motivo.strip():
        raise ErrorNegocio("Indica el motivo de la anulación.")
    for mov in MovimientoInventario.objects.filter(pedido=pedido, tipo="salida").select_related("insumo"):
        insumo = mov.insumo
        insumo.stock_actual += mov.cantidad
        insumo.save(update_fields=["stock_actual"])
        MovimientoInventario.objects.create(insumo=insumo, tipo="entrada", cantidad=mov.cantidad, pedido=pedido)
    pedido.estado = "anulado"
    pedido.save(update_fields=["estado"])
    auditar(usuario, "anulacion_pedido", pedido=pedido.pk, motivo=motivo, total=str(pedido.total))


@transaction.atomic
def registrar_entrada(insumo, cantidad, usuario):
    insumo.stock_actual += cantidad
    insumo.save(update_fields=["stock_actual"])
    MovimientoInventario.objects.create(insumo=insumo, tipo="entrada", cantidad=cantidad)
    if not insumo.bajo_minimo():
        insumo.alertas.filter(atendida=False).update(atendida=True)


@transaction.atomic
def ajustar_stock(insumo, nuevo, usuario, motivo):
    if not motivo.strip():
        raise ErrorNegocio("Indica el motivo del ajuste.")
    antes = insumo.stock_actual
    insumo.stock_actual = nuevo
    insumo.save(update_fields=["stock_actual"])
    MovimientoInventario.objects.create(insumo=insumo, tipo="ajuste", cantidad=nuevo - antes)
    auditar(usuario, "ajuste_stock", insumo=insumo.nombre, antes=str(antes), despues=str(nuevo), motivo=motivo)


@transaction.atomic
def registrar_pago(pedido, metodo, monto, usuario):
    if metodo not in Pago.Metodo.values:
        raise ErrorNegocio("Elige un medio de pago válido: efectivo, tarjeta o transferencia.")
    if pedido.estado == "anulado":
        raise ErrorNegocio("No se puede cobrar un pedido anulado.")
    if monto <= 0:
        raise ErrorNegocio("El monto debe ser mayor que cero.")
    if monto > pedido.saldo():
        raise ErrorNegocio("El monto supera el saldo pendiente del pedido.")
    Pago.objects.create(pedido=pedido, metodo=metodo, monto=monto, usuario=usuario)


def resumen_caja():
    """Pagos aún no incluidos en un cierre, sumados por método de pago."""
    filas = Pago.objects.filter(cierre__isnull=True).values("metodo").annotate(t=Sum("monto"))
    return {m: next((f["t"] for f in filas if f["metodo"] == m), Decimal(0)) for m, _ in Pago.Metodo.choices}


@transaction.atomic
def cerrar_caja(usuario, contados):
    """RF06: cuadra por método (efectivo, tarjeta, transferencia) contra lo registrado."""
    esperados = resumen_caja()
    desglose, esp_total, con_total = {}, Decimal(0), Decimal(0)
    for metodo, esperado in esperados.items():
        contado = leer_entero(contados.get(metodo) or "0", f"Contado en {metodo}")
        desglose[metodo] = {"esperado": str(esperado), "contado": str(contado), "diferencia": str(contado - esperado)}
        esp_total += esperado
        con_total += contado
    cierre = CierreCaja.objects.create(
        usuario=usuario, monto_esperado=esp_total, monto_contado=con_total,
        diferencia=con_total - esp_total, desglose=desglose)
    Pago.objects.filter(cierre__isnull=True).update(cierre=cierre)
    if cierre.diferencia != 0:
        auditar(usuario, "cierre_caja_con_diferencia", cierre=cierre.pk, diferencia=str(cierre.diferencia))
    return cierre
