"""Reglas de negocio. Las vistas solo validan permisos y llaman a estas funciones."""
import re
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    DetalleComponente, IngredienteOpcion,
    Agregado, AlertaStock, CierreCaja, Cliente, Comanda, DetalleAgregado, DetallePedido, Insumo,
    MovimientoInventario, Pago, Pedido, PedidoDomicilio, PedidoLocal,
    PedidoRetiro, Producto, Receta, RecetaAgregado, RegistroAuditoria,
)

CANALES = ("local", "retiro", "domicilio")
MAX_CANTIDAD_AGREGADO = 99


class ErrorNegocio(Exception):
    pass


_ENTERO = re.compile(r"^\d{1,9}$")
_TELEFONO = re.compile(r"^\+?[0-9 ]{6,20}$")
MAX_CANTIDAD_LINEA = 99
MAX_DIRECCION = 200


def _cantidad_entera(valor):
    """Cantidad de una línea del pedido (H-05). Solo enteros: 1.5, «abc» o true se rechazan en vez de
    convertirse en silencio (int(1.5) daba 1 y el pedido se cobraba por una unidad)."""
    if isinstance(valor, bool):
        raise ErrorNegocio("La cantidad debe ser un número entero.")
    if isinstance(valor, int):
        cantidad = valor
    else:
        texto = str(valor).strip()
        if not _ENTERO.match(texto):
            raise ErrorNegocio("La cantidad debe ser un número entero, sin decimales.")
        cantidad = int(texto)
    if cantidad < 0 or cantidad > MAX_CANTIDAD_LINEA:
        raise ErrorNegocio(f"La cantidad de cada producto debe estar entre 1 y {MAX_CANTIDAD_LINEA}.")
    return cantidad
# Stock: hasta 3 decimales con coma. Con punto solo 2, porque «1.500» podría ser mil quinientos y no 1,5.
_DECIMAL = re.compile(r"^\d{1,9}(,\d{1,3}|\.\d{1,2})?$")


def leer_entero(valor, campo="El valor"):
    """Dinero en pesos: solo dígitos. Rechaza letras, símbolos, negativos, 'NaN' y notación científica."""
    texto = str(valor if valor is not None else "").strip()
    if not _ENTERO.match(texto):
        raise ErrorNegocio(f"{campo}: escribe solo números enteros, sin letras, puntos ni símbolos.")
    return Decimal(texto)


def leer_decimal(valor, campo="El valor"):
    """Cantidades de insumos: dígitos y, opcionalmente, coma con hasta 3 decimales (o punto con hasta 2)."""
    texto = str(valor if valor is not None else "").strip()
    if not _DECIMAL.match(texto):
        raise ErrorNegocio(f"{campo}: escribe solo números (hasta 3 decimales, con coma), sin letras ni símbolos.")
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


def _id_valido(valor, mensaje):
    texto = str(valor).strip()
    if not _ENTERO.match(texto):
        raise ErrorNegocio(mensaje)
    return int(texto)


def _leer_ids(valor, mensaje):
    valor = valor or []
    if not isinstance(valor, (list, tuple)):
        raise ErrorNegocio(mensaje)
    return {_id_valido(x, mensaje) for x in valor}


def _leer_componentes(lista):
    """Componentes de un combo (por ejemplo Completo 1 y Completo 2), cada uno con su producto, lo que se le
    quita («sin») y sus agregados, de forma independiente."""
    if not lista:
        return None
    if not isinstance(lista, (list, tuple)):
        raise ErrorNegocio("Datos de los componentes del combo no válidos.")
    salida = []
    for c in lista:
        if not isinstance(c, dict):
            raise ErrorNegocio("Datos de los componentes del combo no válidos.")
        producto, opcion = c.get("producto"), c.get("opcion")
        if (producto is None) == (opcion is None):
            raise ErrorNegocio("Cada componente debe llevar un producto o una opción personalizada (solo uno).")
        salida.append({
            "grupo": _id_valido(c.get("grupo"), "Componente del combo no válido."),
            "posicion": _id_valido(c.get("posicion"), "Componente del combo no válido."),
            "producto": _id_valido(producto, "Producto de un componente no válido.") if producto is not None else None,
            "opcion": _id_valido(opcion, "Opción de un componente no válida.") if opcion is not None else None,
            "sin": _leer_ids(c.get("sin"), "Hay un ingrediente no válido en el pedido."),
            "agregados": _leer_agregados(c.get("agregados")),
        })
    return salida


def opciones_de(grupo):
    """Todo lo que se puede elegir en un componente, en el mismo orden que ve el garzón: primero los productos
    registrados (activos, por nombre) y después los personalizados (en el orden en que se crearon).
    Devuelve [("p", Producto) | ("o", OpcionPersonalizada)]."""
    return ([("p", o) for o in grupo.opciones.all() if o.activo] + [("o", o) for o in grupo.personalizadas.all()])


def ingredientes_de(tipo, obj):
    """Ids de los insumos que lleva un producto registrado o una opción personalizada."""
    return {r.insumo_id for r in (obj.recetas.all() if tipo == "p" else obj.ingredientes.all())}


def _plan_componentes(prod, pedidos):
    """Arma los componentes del combo. Los que el garzón no personalizó quedan con la primera opción disponible
    y sin cambios. Devuelve la lista completa (Completo 1, Completo 2…) ya validada."""
    grupos = list(prod.componentes.prefetch_related("opciones__recetas", "personalizadas__ingredientes"))
    if not grupos:
        if pedidos:
            raise ErrorNegocio(f"«{prod.nombre}» no es un combo: no tiene componentes que editar.")
        return []
    esperados = {(g.pk, p) for g in grupos for p in range(1, g.cantidad + 1)}
    por_clave = {}
    for c in pedidos or []:
        clave = (c["grupo"], c["posicion"])
        if clave not in esperados:
            raise ErrorNegocio(f"«{prod.nombre}»: hay un componente que no existe en el combo.")
        if clave in por_clave:
            raise ErrorNegocio(f"«{prod.nombre}»: un componente viene repetido.")
        por_clave[clave] = c
    plan = []
    for g in grupos:
        disponibles = opciones_de(g)
        if not disponibles:
            raise ErrorNegocio(f"El combo «{prod.nombre}» no tiene productos disponibles para «{g.nombre}»: "
                               "avisa al administrador.")
        por_eleccion = {(tipo, obj.pk): (tipo, obj) for tipo, obj in disponibles}
        for pos in range(1, g.cantidad + 1):
            c = por_clave.get((g.pk, pos))
            if c is None:
                tipo, obj = disponibles[0]
                c = {"sin": set(), "agregados": []}
            else:
                clave = ("p", c["producto"]) if c["producto"] is not None else ("o", c["opcion"])
                if clave not in por_eleccion:
                    raise ErrorNegocio(f"«{prod.nombre}»: eso no se puede elegir en «{g.nombre} {pos}».")
                tipo, obj = por_eleccion[clave]
            if not c["sin"] <= ingredientes_de(tipo, obj):
                raise ErrorNegocio(f"«{obj.nombre}» no lleva ese ingrediente: no se puede quitar.")
            plan.append({"grupo": g, "posicion": pos, "producto": obj if tipo == "p" else None,
                         "opcion": obj if tipo == "o" else None, "sin": c["sin"], "agregados": c["agregados"]})
    return plan


def _leer_items(items):
    """Cada línea trae producto y cantidad y, opcionalmente, «sin» (ingredientes que se quitan en esa línea)
    y «agregados» propios (cantidad por unidad), por ejemplo: un completo sin palta y con queso extra."""
    if not isinstance(items, (list, tuple)):
        raise ErrorNegocio("Datos del pedido no válidos.")
    lineas = []
    for i in items:
        cantidad = _cantidad_entera(i["cantidad"])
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
        lineas.append((int(i["producto"]), cantidad, quitar, _leer_agregados(i.get("agregados")),
                       _leer_componentes(i.get("componentes"))))
    return lineas


def _leer_extras(items, agregados):
    """Agregados (sueltos, de una línea o de un componente) que se usan; todos deben existir y estar activos."""
    ids_agregados = ({a for a, _ in agregados} | {a for _, _, _, propios, _ in items for a, _ in propios}
                     | {a for _, _, _, _, comps in items for c in (comps or []) for a, _ in c["agregados"]})
    extras = Agregado.objects.in_bulk(ids_agregados)
    for aid in ids_agregados:
        extra = extras.get(aid)
        if not extra or not extra.activo:
            raise ErrorNegocio("Hay un agregado que no existe o está inactivo.")
    return extras


def _guardar_lineas(pedido, items, agregados, extras, en_caja=False):
    """Guarda productos y agregados en el pedido. Devuelve los ids creados: (detalles, agregados)."""
    detalles, creados = [], []

    def guardar_extra(extra, cantidad, **destino):
        creados.append(DetalleAgregado.objects.create(
            pedido=pedido, agregado=extra, cantidad=cantidad, precio_unitario=extra.precio,
            agregado_en_caja=en_caja, **destino).pk)

    productos = Producto.objects.in_bulk([p for p, _, _, _, _ in items])
    for pid, cant, quitar, propios, comps in items:
        prod = productos.get(pid)
        if not prod or not prod.activo:
            raise ErrorNegocio("Hay un producto que no existe o está inactivo.")
        ingredientes = {r.insumo_id for r in prod.recetas.all()}
        if not quitar <= ingredientes:
            raise ErrorNegocio(f"«{prod.nombre}» no lleva ese ingrediente: no se puede quitar.")
        detalle = DetallePedido.objects.create(pedido=pedido, producto=prod, cantidad=cant, precio_unitario=prod.precio,
                                               agregado_en_caja=en_caja)
        detalles.append(detalle.pk)
        if quitar:
            detalle.sin_insumos.set(quitar)
        for aid, por_unidad in propios:      # los agregados de una línea se aplican a cada unidad de esa línea
            extra = extras[aid]
            guardar_extra(extra, por_unidad * cant, detalle=detalle)
        for parte in _plan_componentes(prod, comps):     # combos: cada componente se guarda y se descuenta por separado
            elegido = parte["producto"] or parte["opcion"]
            dc = DetalleComponente.objects.create(detalle=detalle, grupo=parte["grupo"], nombre_grupo=parte["grupo"].nombre,
                                                  posicion=parte["posicion"], producto=parte["producto"],
                                                  opcion=parte["opcion"], nombre_elegido=elegido.nombre)
            if parte["sin"]:
                dc.sin_insumos.set(parte["sin"])
            for aid, por_unidad in parte["agregados"]:
                extra = extras[aid]
                guardar_extra(extra, por_unidad * cant, detalle=detalle, componente=dc)
    for aid, cantidad in agregados:
        guardar_extra(extras[aid], cantidad)
    return detalles, creados


@transaction.atomic
def crear_pedido(usuario, canal, datos, items, observaciones="", agregados=None):
    """Guarda el pedido, la comanda y los descuentos de stock en una sola transacción."""
    if canal not in CANALES:
        raise ErrorNegocio("Debes elegir el canal de venta: Local, Retiro o Domicilio.")
    items = _leer_items(items)
    if not items:
        raise ErrorNegocio("El pedido no tiene productos.")
    agregados = _leer_agregados(agregados)
    extras = _leer_extras(items, agregados)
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
        if not _TELEFONO.match(tel):      # H-06
            raise ErrorNegocio("Teléfono no válido: usa solo números, espacios y +, entre 6 y 20 caracteres.")
        if len(dire) > MAX_DIRECCION:
            raise ErrorNegocio(f"La dirección no puede superar los {MAX_DIRECCION} caracteres.")
        envio = leer_entero(datos.get("envio") or "0", "Costo de envío")
        sumar = datos.get("sumar_envio", True)
        if not isinstance(sumar, bool):
            raise ErrorNegocio("Indica si la carrera se suma al total del pedido.")
        cliente = Cliente.objects.create(nombre=nombre[:100], telefono=tel, direccion=dire)
        pedido = PedidoDomicilio.objects.create(cliente=cliente, costo_envio=envio, sumar_envio=sumar, **base)

    nuevos = _guardar_lineas(pedido, items, agregados, extras)
    pedido.total = pedido.calcular_total()
    pedido.save(update_fields=["total"])
    Comanda.objects.create(pedido=pedido)
    descontar_insumos(pedido.pk, *nuevos)
    return pedido


def limite_caja():
    """Caja trabaja con los pedidos de las últimas 24 horas."""
    return timezone.now() - timedelta(days=1)


@transaction.atomic
def agregar_a_pedido(pedido_id, usuario, items, agregados=None):
    """Caja suma productos a un pedido existente: sube el total, descuenta solo lo nuevo y avisa a la cocina.
    Si la comanda ya estaba lista, se reabre únicamente con lo agregado."""
    pedido = Pedido.objects.select_for_update().get(pk=pedido_id)
    if pedido.estado == "anulado":
        raise ErrorNegocio("El pedido está anulado: no se le pueden agregar productos.")
    if pedido.fecha_hora < limite_caja():
        raise ErrorNegocio("El pedido tiene más de 24 horas: crea un pedido nuevo.")
    items, agregados = _leer_items(items or []), _leer_agregados(agregados)
    if not items and not agregados:
        raise ErrorNegocio("Elige al menos un producto o agregado.")
    extras = _leer_extras(items, agregados)
    comanda, _ = Comanda.objects.get_or_create(pedido=pedido)
    if comanda.estado == "lista":
        pedido.detalles.update(listo=True)
        pedido.agregados.update(listo=True)
        comanda.estado, comanda.hora_llegada = "pendiente", timezone.now()
        comanda.save(update_fields=["estado", "hora_llegada"])
        pedido.estado = "activo"
    detalles, sumados = _guardar_lineas(pedido, items, agregados, extras, en_caja=True)
    antes, pedido.total = pedido.total, pedido.calcular_total()
    pedido.save(update_fields=["total", "estado"])
    descontar_insumos(pedido.pk, detalles, sumados)
    auditar(usuario, "pedido_editado_en_caja", pedido=pedido.pk, total_antes=str(antes), total=str(pedido.total),
            agregado=[f"{d.cantidad} × {d.producto.nombre}" for d in pedido.detalles.filter(pk__in=detalles).select_related("producto")]
            + [f"{a.cantidad} × {a.agregado.nombre}" for a in pedido.agregados.filter(pk__in=sumados).select_related("agregado")])
    return pedido


@transaction.atomic
def descontar_insumos(pedido_id, detalles, agregados):
    """Descuenta los insumos de esas líneas (ids) del pedido, sin permitir stock insuficiente."""
    pedido = Pedido.objects.get(pk=pedido_id)
    necesarios = {}
    for detalle in pedido.detalles.filter(pk__in=detalles).select_related("producto").prefetch_related(
            "sin_insumos", "componentes__producto", "componentes__sin_insumos"):
        for comp in detalle.componentes.all():       # combos: la receta de cada componente, menos lo que se le quitó
            sin_comp = {i.pk for i in comp.sin_insumos.all()}
            lineas = (Receta.objects.filter(producto_id=comp.producto_id) if comp.producto_id
                      else IngredienteOpcion.objects.filter(opcion_id=comp.opcion_id) if comp.opcion_id else [])
            for receta in lineas:
                if receta.insumo_id not in sin_comp:
                    necesarios[receta.insumo_id] = (
                        necesarios.get(receta.insumo_id, Decimal(0)) + receta.cantidad_por_unidad * detalle.cantidad)
        quitados = {i.pk for i in detalle.sin_insumos.all()}
        for receta in Receta.objects.filter(producto=detalle.producto):
            if receta.insumo_id in quitados:      # «sin palta»: ese insumo NO se descuenta del inventario
                continue
            necesarios[receta.insumo_id] = (
                necesarios.get(receta.insumo_id, Decimal(0)) + receta.cantidad_por_unidad * detalle.cantidad)
    for detalle in pedido.agregados.filter(pk__in=agregados).select_related("agregado"):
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
def cambiar_estado_comanda(comanda, nuevo, vistos=None):
    """«vistos»: cuántas líneas mostraba la pantalla de cocina. Si caja agregó algo justo antes, no se marca lista sin verlo."""
    # Se lee el estado actual (y se bloquea la fila): el pedido pudo anularse mientras la cocina lo tenía en pantalla.
    if Pedido.objects.select_for_update().get(pk=comanda.pedido_id).estado == "anulado":
        raise ErrorNegocio("El pedido fue anulado: no se puede cambiar su comanda.")
    comanda.refresh_from_db(fields=["estado"])
    validos = {"pendiente": ("preparacion",), "preparacion": ("lista",)}
    if nuevo not in validos.get(comanda.estado, ()):
        raise ErrorNegocio("Cambio de estado no permitido.")
    if nuevo == "lista" and vistos is not None:
        pedido = comanda.pedido
        if vistos != (pedido.detalles.filter(listo=False).count()
                      + pedido.agregados.filter(listo=False, detalle__isnull=True).count()):
            raise ErrorNegocio("Se agregaron productos a este pedido: revisa la comanda antes de marcarla lista.")
    comanda.estado = nuevo
    comanda.save(update_fields=["estado"])
    if nuevo == "lista":
        Pedido.objects.filter(pk=comanda.pedido_id).update(estado="listo")


@transaction.atomic
def anular_pedido(pedido, usuario, motivo, metodo_devolucion="", reponer=True):
    """Anula el pedido, repone el stock (salvo reponer=False: la comida ya se preparó) y, si tenía pagos, registra la devolución. Devuelve el monto devuelto.
    «metodo_devolucion» vacío = se devuelve por el mismo medio con que se pagó."""
    if metodo_devolucion and metodo_devolucion not in Pago.Metodo.values:
        raise ErrorNegocio("Elige un medio de devolución válido: efectivo, tarjeta o transferencia.")
    if Pedido.objects.select_for_update().get(pk=pedido.pk).estado == "anulado":
        raise ErrorNegocio("El pedido ya estaba anulado.")
    if not motivo.strip():
        raise ErrorNegocio("Indica el motivo de la anulación.")
    salidas = MovimientoInventario.objects.filter(pedido=pedido, tipo="salida").order_by("insumo_id", "pk")
    for mov in salidas if reponer else ():
        insumo = Insumo.objects.select_for_update().get(pk=mov.insumo_id)      # se relee: puede haber varias salidas del mismo insumo
        insumo.stock_actual += mov.cantidad
        insumo.save(update_fields=["stock_actual"])
        MovimientoInventario.objects.create(insumo=insumo, tipo="entrada", cantidad=mov.cantidad, pedido=pedido)
    pedido.estado = "anulado"
    pedido.save(update_fields=["estado"])
    auditar(usuario, "anulacion_pedido", pedido=pedido.pk, motivo=motivo, total=str(pedido.total),
            repone_ingredientes=reponer)
    return _devolver_pagos(pedido, usuario, motivo, metodo_devolucion)


def _devolver_pagos(pedido, usuario, motivo, metodo):
    """La devolución es un pago negativo en la caja abierta: los pagos originales y los cierres anteriores no cambian."""
    pagado = {}
    for pago in Pago.objects.filter(pedido=pedido):
        pagado[pago.metodo] = pagado.get(pago.metodo, Decimal(0)) + pago.monto
    total = sum(pagado.values(), Decimal(0))
    if total <= 0:
        return Decimal(0)
    devolver = {metodo: total} if metodo else {m: t for m, t in pagado.items() if t}
    for m, monto in devolver.items():
        Pago.objects.create(pedido=pedido, metodo=m, monto=-monto, usuario=usuario)
    auditar(usuario, "devolucion_pago", pedido=pedido.pk, motivo=motivo, total=str(total),
            medios={m: str(monto) for m, monto in devolver.items()})
    return total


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
    pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)      # evita cobrar dos veces o cobrar algo recién anulado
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
