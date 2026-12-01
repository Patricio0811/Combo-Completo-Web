"""Reglas de negocio. Las vistas solo validan permisos y llaman a estas funciones."""
import re
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from .models import (
    Agregado, AlertaStock, CierreCaja, Cliente, Comanda, ComponenteCombo, DetalleAgregado, DetallePedido,
    EleccionComponenteCombo, Insumo, InsumoExtraComponenteCombo, MovimientoInventario, Pago, Pedido,
    PedidoDomicilio, PedidoLocal, PedidoRetiro, Producto, Receta, RecetaAgregado, RegistroAuditoria,
)

CANALES = ("local", "retiro", "domicilio")
MAX_CANTIDAD_AGREGADO = 99
MAX_CANTIDAD_COMBO = 99
_CANTIDAD_EXTRA = re.compile(r"^\d{1,6}([.,]\d{1,2})?$")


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


def _leer_configuraciones_combo(producto, cantidad, configuraciones):
    componentes = list(producto.componentes.prefetch_related("opciones", "opciones__componentes"))
    if not componentes:
        if configuraciones not in (None, []):
            raise ErrorNegocio(f"El producto «{producto.nombre}» no tiene componentes configurables.")
        return []
    if not isinstance(configuraciones, list) or len(configuraciones) != cantidad:
        raise ErrorNegocio(f"Debes configurar cada una de las {cantidad} unidades de «{producto.nombre}».")

    por_id = {componente.pk: componente for componente in componentes}
    permitidos = {
        componente.pk: {
            opcion.pk: opcion for opcion in componente.opciones.filter(activo=True, componentes__isnull=True)
        }
        for componente in componentes
    }
    resultado = []
    for combo_indice, seleccion in enumerate(configuraciones):
        if not isinstance(seleccion, list):
            raise ErrorNegocio("Los componentes elegidos no son válidos.")
        contados = {pk: 0 for pk in por_id}
        for entrada in seleccion:
            if not isinstance(entrada, dict):
                raise ErrorNegocio("Los componentes elegidos no son válidos.")
            try:
                componente_id = int(entrada["componente"])
                producto_id = int(entrada["producto"])
            except (KeyError, TypeError, ValueError):
                raise ErrorNegocio("Cada componente debe tener un producto elegido.")
            componente = por_id.get(componente_id)
            opcion = permitidos.get(componente_id, {}).get(producto_id)
            if not componente or not opcion:
                raise ErrorNegocio("El producto elegido no está permitido para ese componente.")
            contados[componente_id] += 1
            if contados[componente_id] > componente.cantidad:
                raise ErrorNegocio("Elegiste más productos de los permitidos para un componente.")

            recetas = {receta.insumo_id: receta for receta in Receta.objects.filter(producto=opcion)}
            omitidos_raw = entrada.get("omitir", [])
            if not isinstance(omitidos_raw, list):
                raise ErrorNegocio("Los ingredientes que quieres quitar no son válidos.")
            try:
                omitidos_ids = [int(pk) for pk in omitidos_raw]
            except (TypeError, ValueError):
                raise ErrorNegocio("Los ingredientes que quieres quitar no son válidos.")
            if len(set(omitidos_ids)) != len(omitidos_ids) or any(pk not in recetas for pk in omitidos_ids):
                raise ErrorNegocio("Solo puedes quitar ingredientes de la receta del producto elegido.")

            insumos_extra_raw = entrada.get("insumos_extra", [])
            if not isinstance(insumos_extra_raw, list):
                raise ErrorNegocio("Los ingredientes extra no son válidos.")
            insumos_extra = []
            vistos = set()
            for extra in insumos_extra_raw:
                try:
                    insumo_id = int(extra["insumo"])
                    texto_cantidad = str(extra["cantidad"]).strip()
                except (KeyError, TypeError, ValueError):
                    raise ErrorNegocio("Los ingredientes extra no son válidos.")
                if not _CANTIDAD_EXTRA.match(texto_cantidad):
                    raise ErrorNegocio("La cantidad de un ingrediente extra debe ser un número válido.")
                cantidad_extra = Decimal(texto_cantidad.replace(",", "."))
                if cantidad_extra <= 0 or cantidad_extra > MAX_CANTIDAD_COMBO:
                    raise ErrorNegocio("La cantidad de un ingrediente extra debe ser mayor que cero y como máximo 99.")
                if insumo_id in vistos or insumo_id in omitidos_ids:
                    raise ErrorNegocio("No repitas un ingrediente extra ni agregues uno que quitaste.")
                insumo = Insumo.objects.filter(pk=insumo_id).first()
                if not insumo:
                    raise ErrorNegocio("Hay un ingrediente extra que no existe.")
                vistos.add(insumo_id)
                insumos_extra.append((insumo, cantidad_extra))

            agregados_raw = entrada.get("agregados", [])
            if not isinstance(agregados_raw, list):
                raise ErrorNegocio("Los agregados extra no son válidos.")
            agregados = _leer_agregados(agregados_raw)
            for agregado_raw in agregados_raw:
                try:
                    if int(agregado_raw["cantidad"]) < 1:
                        raise ErrorNegocio("La cantidad de un agregado extra debe ser mayor que cero.")
                except (KeyError, TypeError, ValueError):
                    raise ErrorNegocio("Los agregados extra no son válidos.")
            agregados_objs = Agregado.objects.in_bulk([pk for pk, _ in agregados])
            if any(not agregados_objs.get(pk) or not agregados_objs[pk].activo for pk, _ in agregados):
                raise ErrorNegocio("Hay un agregado extra que no existe o está inactivo.")
            resultado.append({
                "combo_indice": combo_indice,
                "componente": componente,
                "producto": opcion,
                "posicion": contados[componente_id] - 1,
                "omitidos": [recetas[pk].insumo for pk in omitidos_ids],
                "insumos_extra": insumos_extra,
                "agregados": [(agregados_objs[pk], numero) for pk, numero in agregados],
            })
        if any(contados[pk] != componente.cantidad for pk, componente in por_id.items()):
            raise ErrorNegocio("Elige un producto para cada unidad de cada componente.")
    return resultado


@transaction.atomic
def crear_pedido(usuario, canal, datos, items, observaciones="", agregados=None):
    """Guarda el pedido, la comanda y los descuentos de stock en una sola transacción."""
    if canal not in CANALES:
        raise ErrorNegocio("Debes elegir el canal de venta: Local, Retiro o Domicilio.")
    if not isinstance(items, (list, tuple)):
        raise ErrorNegocio("Los productos del pedido no son válidos.")
    items_raw = items
    items = []
    for item in items_raw:
        try:
            producto_id, cantidad = int(item["producto"]), int(item["cantidad"])
        except (KeyError, TypeError, ValueError):
            raise ErrorNegocio("Los productos del pedido no son válidos.")
        if cantidad < 0 or cantidad > MAX_CANTIDAD_COMBO:
            raise ErrorNegocio(f"La cantidad por producto debe estar entre 1 y {MAX_CANTIDAD_COMBO}.")
        if cantidad:
            items.append((producto_id, cantidad, item.get("configuraciones")))
    if not items:
        raise ErrorNegocio("El pedido no tiene productos.")
    agregados = _leer_agregados(agregados)
    extras = Agregado.objects.in_bulk([a for a, _ in agregados])
    for aid, _ in agregados:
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

    productos = Producto.objects.in_bulk([pid for pid, _, _ in items])
    configuraciones = []
    for pid, cant, datos_combo in items:
        prod = productos.get(pid)
        if not prod or not prod.activo:
            raise ErrorNegocio("Hay un producto que no existe o está inactivo.")
        configuraciones.append((prod, cant, _leer_configuraciones_combo(prod, cant, datos_combo)))
    for prod, cant, elecciones in configuraciones:
        detalle = DetallePedido.objects.create(
            pedido=pedido, producto=prod, cantidad=cant, precio_unitario=prod.precio)
        for seleccion in elecciones:
            eleccion = EleccionComponenteCombo.objects.create(
                detalle=detalle,
                componente=seleccion["componente"],
                producto=seleccion["producto"],
                combo_indice=seleccion["combo_indice"],
                posicion=seleccion["posicion"],
            )
            eleccion.ingredientes_omitidos.set(seleccion["omitidos"])
            InsumoExtraComponenteCombo.objects.bulk_create([
                InsumoExtraComponenteCombo(eleccion=eleccion, insumo=insumo, cantidad=cantidad_extra)
                for insumo, cantidad_extra in seleccion["insumos_extra"]
            ])
            for agregado, cantidad_extra in seleccion["agregados"]:
                DetalleAgregado.objects.create(
                    pedido=pedido, agregado=agregado, cantidad=cantidad_extra,
                    precio_unitario=agregado.precio, eleccion=eleccion)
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
    """Descuenta las recetas base y las personalizaciones sin permitir stock insuficiente."""
    pedido = Pedido.objects.get(pk=pedido_id)
    necesarios = {}
    for detalle in pedido.detalles.select_related("producto"):
        for receta in Receta.objects.filter(producto=detalle.producto):
            necesarios[receta.insumo_id] = (
                necesarios.get(receta.insumo_id, Decimal(0)) + receta.cantidad_por_unidad * detalle.cantidad)
        for eleccion in detalle.elecciones.select_related("producto").prefetch_related(
                "ingredientes_omitidos", "insumos_extra"):
            omitidos = eleccion.ingredientes_omitidos.values_list("pk", flat=True)
            for receta in Receta.objects.filter(producto=eleccion.producto).exclude(insumo_id__in=omitidos):
                necesarios[receta.insumo_id] = necesarios.get(receta.insumo_id, Decimal(0)) + receta.cantidad_por_unidad
            for extra in eleccion.insumos_extra.all():
                necesarios[extra.insumo_id] = necesarios.get(extra.insumo_id, Decimal(0)) + extra.cantidad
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
