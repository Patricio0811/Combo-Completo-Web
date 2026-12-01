"""Personalizar una línea del pedido: quitar ingredientes («sin palta») y sumar agregados a ese producto.
Lo que se quita NO se descuenta del inventario; lo que se agrega SÍ."""
import json
from decimal import Decimal

from django.urls import reverse

from . import services
from .models import (Agregado, DetalleAgregado, DetallePedido, Insumo, MovimientoInventario, Pedido, Receta,
                     RecetaAgregado)
from .test_agregados import AgregadosBase


class PersonalizacionBase(AgregadosBase):
    def setUp(self):
        super().setUp()
        self.palta = Insumo.objects.create(nombre="Palta", unidad="kg", stock_actual=1, stock_minimo=0)
        Receta.objects.create(producto=self.prod, insumo=self.palta, cantidad_por_unidad=Decimal("0.050"))
        self.tomate = Insumo.objects.create(nombre="Tomate", unidad="kg", stock_actual=1, stock_minimo=0)  # NO está en la receta

    def pedir_lineas(self, lineas, agregados=None):
        items = [{"producto": self.prod.pk, **l} for l in lineas]
        return services.crear_pedido(self.garzon, "retiro", {"nombre": "Ana"}, items, agregados=agregados)

    def stock(self, insumo):
        insumo.refresh_from_db()
        return insumo.stock_actual


class QuitarIngredientesTests(PersonalizacionBase):
    def test_sin_palta_no_descuenta_la_palta_pero_si_el_resto(self):
        p = self.pedir_lineas([{"cantidad": 1, "sin": [self.palta.pk]}])
        self.assertEqual(self.stock(self.palta), 1)                       # la palta no se tocó
        self.assertEqual(self.stock(self.pan), 9)                         # el pan sí
        self.assertFalse(MovimientoInventario.objects.filter(pedido=p, insumo=self.palta).exists())
        self.assertEqual(p.total, 3000)                                   # quitar un ingrediente no cambia el precio

    def test_el_mismo_producto_con_y_sin_palta_en_un_pedido(self):
        self.pedir_lineas([{"cantidad": 1, "sin": [self.palta.pk]}, {"cantidad": 2}])
        self.assertEqual(self.stock(self.palta), Decimal("0.90"))        # solo las 2 unidades normales: 2 x 0,05
        self.assertEqual(self.stock(self.pan), 7)                         # las 3 unidades llevan pan

    def test_sin_palta_aplica_a_todas_las_unidades_de_la_linea(self):
        self.pedir_lineas([{"cantidad": 3, "sin": [self.palta.pk]}])
        self.assertEqual((self.stock(self.palta), self.stock(self.pan)), (1, 7))

    def test_se_pueden_quitar_todos_los_ingredientes(self):
        self.pedir_lineas([{"cantidad": 1, "sin": [self.palta.pk, self.pan.pk]}])
        self.assertEqual((self.stock(self.palta), self.stock(self.pan)), (1, 10))

    def test_no_se_puede_quitar_un_ingrediente_que_el_producto_no_lleva(self):
        antes = (Pedido.objects.count(), DetallePedido.objects.count())
        with self.assertRaises(services.ErrorNegocio):
            self.pedir_lineas([{"cantidad": 1, "sin": [self.tomate.pk]}])
        self.assertEqual((Pedido.objects.count(), DetallePedido.objects.count()), antes)   # nada queda guardado
        self.assertEqual(self.stock(self.pan), 10)

    def test_datos_de_ingredientes_no_validos_se_rechazan(self):
        for malo in ("palta", [self.palta.pk, "abc"], [-1], [1.5], ["1; DROP TABLE x"]):
            with self.assertRaises(services.ErrorNegocio, msg=repr(malo)):
                self.pedir_lineas([{"cantidad": 1, "sin": malo}])
        self.assertEqual(Pedido.objects.count(), 0)

    def test_anular_repone_solo_lo_que_se_descuento(self):
        p = self.pedir_lineas([{"cantidad": 1, "sin": [self.palta.pk]}])
        services.anular_pedido(p, self.admin, "cliente se fue")
        self.assertEqual((self.stock(self.palta), self.stock(self.pan)), (1, 10))          # la palta no «aparece» de más

    def test_los_pedidos_sin_personalizar_siguen_igual(self):
        self.pedir_lineas([{"cantidad": 2}])
        self.assertEqual((self.stock(self.palta), self.stock(self.pan)), (Decimal("0.90"), 8))


class AgregadosPorProductoTests(PersonalizacionBase):
    def test_el_agregado_de_una_linea_descuenta_y_suma_por_cada_unidad(self):
        p = self.pedir_lineas([{"cantidad": 2, "agregados": [{"agregado": self.extra.pk, "cantidad": 1}]}])
        self.assertEqual(p.total, 2 * (3000 + 500))
        self.assertEqual(self.stock(self.salsa), Decimal("0.8"))                           # 2 unidades x 0,1
        da = DetalleAgregado.objects.get(pedido=p)
        self.assertEqual((da.cantidad, da.detalle.producto_id), (2, self.prod.pk))        # queda ligado a su producto

    def test_agregado_y_sin_en_la_misma_linea(self):
        p = self.pedir_lineas([{"cantidad": 1, "sin": [self.palta.pk],
                                "agregados": [{"agregado": self.extra.pk, "cantidad": 2}]}])
        self.assertEqual(p.total, 3000 + 2 * 500)
        self.assertEqual((self.stock(self.palta), self.stock(self.salsa)), (1, Decimal("0.8")))

    def test_agregado_de_linea_y_agregado_suelto_no_se_duplican(self):
        self.pedir_lineas([{"cantidad": 1, "agregados": [{"agregado": self.extra.pk, "cantidad": 1}]}],
                          agregados=[{"agregado": self.extra.pk, "cantidad": 1}])
        self.assertEqual(self.stock(self.salsa), Decimal("0.8"))                           # 0,1 de la línea + 0,1 del suelto

    def test_agregado_inexistente_inactivo_o_invalido_en_una_linea(self):
        self.extra.activo = False; self.extra.save()
        for ag in ([{"agregado": self.extra.pk, "cantidad": 1}], [{"agregado": 99999, "cantidad": 1}],
                   [{"agregado": "x", "cantidad": 1}], [{"agregado": self.extra.pk, "cantidad": "abc"}]):
            with self.assertRaises(services.ErrorNegocio, msg=repr(ag)):
                self.pedir_lineas([{"cantidad": 1, "agregados": ag}])
        self.assertEqual(Pedido.objects.count(), 0)

    def test_sin_stock_del_agregado_de_una_linea_no_guarda_nada(self):
        with self.assertRaises(services.ErrorNegocio):
            self.pedir_lineas([{"cantidad": 20, "agregados": [{"agregado": self.extra.pk, "cantidad": 1}]}])   # necesita 2 kg
        self.assertEqual((Pedido.objects.count(), self.stock(self.pan), self.stock(self.salsa)), (0, 10, 1))

    def test_anular_repone_el_agregado_de_la_linea(self):
        p = self.pedir_lineas([{"cantidad": 1, "agregados": [{"agregado": self.extra.pk, "cantidad": 3}]}])
        self.assertEqual(self.stock(self.salsa), Decimal("0.7"))
        services.anular_pedido(p, self.admin, "error")
        self.assertEqual(self.stock(self.salsa), 1)


class ApiYCocinaTests(PersonalizacionBase):
    def _api(self, items, **extra):
        self.client.force_login(self.garzon)
        cuerpo = {"canal": "retiro", "datos": {"nombre": "Ana"}, "items": items, **extra}
        return self.client.post(reverse("api_pedido_crear"), json.dumps(cuerpo), content_type="application/json")

    def test_la_api_acepta_sin_y_agregados_por_linea(self):
        r = self._api([{"producto": self.prod.pk, "cantidad": 1, "sin": [self.palta.pk],
                        "agregados": [{"agregado": self.extra.pk, "cantidad": 1}]}])
        self.assertEqual((r.status_code, r.json()["total"]), (200, 3500))

    def test_la_api_rechaza_ingredientes_ajenos_con_mensaje_claro(self):
        r = self._api([{"producto": self.prod.pk, "cantidad": 1, "sin": [self.tomate.pk]}])
        self.assertEqual(r.status_code, 400)
        self.assertIn("no se puede quitar", r.json()["error"])

    def test_la_cocina_ve_lo_que_se_quita_y_lo_que_se_agrega(self):
        self._api([{"producto": self.prod.pk, "cantidad": 1, "sin": [self.palta.pk],
                    "agregados": [{"agregado": self.extra.pk, "cantidad": 2}]},
                   {"producto": self.prod.pk, "cantidad": 1}])
        self.client.force_login(self.cocina)
        items = self.client.get(reverse("api_comandas")).json()["comandas"][0]["items"]
        self.assertEqual(len(items), 2)                                                    # sin duplicar agregados de línea
        con, normal = items
        self.assertEqual((con["sin"], con["ag"]), (["Palta"], [{"n": "Salsa verde", "c": 2}]))
        self.assertEqual(normal["sin"], [])
        self.assertEqual({i["n"] for i in con["ins"]}, {"Pan"})                           # la palta no aparece como usada
        self.assertEqual({i["n"] for i in normal["ins"]}, {"Pan", "Palta"})

    def test_la_pantalla_del_garzon_entrega_los_ingredientes_de_cada_producto(self):
        self.client.force_login(self.garzon)
        html = self.client.get(reverse("garzon")).content.decode()
        self.assertIn("Personalizar", html)
        datos = json.loads(html.split('id="datos-productos" type="application/json">')[1].split("</script>")[0])
        completo = next(p for p in datos if p["id"] == self.prod.pk)
        self.assertEqual({i["nombre"] for i in completo["ingredientes"]}, {"Pan", "Palta"})

    def test_nombres_hostiles_de_ingredientes_y_agregados_salen_como_texto_en_la_cocina(self):
        xss = '<img src=x onerror=alert("XSS-7731")>'
        self.palta.nombre = xss; self.palta.save()
        self.extra.nombre = xss; self.extra.save()
        self._api([{"producto": self.prod.pk, "cantidad": 1, "sin": [self.palta.pk],
                    "agregados": [{"agregado": self.extra.pk, "cantidad": 1}]}])
        self.client.force_login(self.cocina)
        r = self.client.get(reverse("api_comandas"))
        self.assertTrue(r["Content-Type"].startswith("application/json"))
        self.assertEqual(r.json()["comandas"][0]["items"][0]["sin"], [xss])                # viaja como texto; cocina.js usa textContent
