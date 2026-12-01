import json
from decimal import Decimal

from django.urls import reverse

from . import services
from .models import (
    Agregado, ComponenteCombo, Insumo, InsumoExtraComponenteCombo, MovimientoInventario, Pedido,
    Producto, Receta, RecetaAgregado,
)
from .tests import Base, COMPONENTES_VACIOS, RECETAS_VACIAS


class CombosBase(Base):
    def setUp(self):
        super().setUp()
        self.palta = Insumo.objects.create(nombre="Palta", unidad="kg", stock_actual=2)
        self.tomate = Insumo.objects.create(nombre="Tomate", unidad="kg", stock_actual=5)
        self.bebida = Insumo.objects.create(nombre="Bebida", unidad="un", stock_actual=10)
        self.salsa_insumo = Insumo.objects.create(nombre="Salsa", unidad="kg", stock_actual=1)
        self.italiano = Producto.objects.create(nombre="Completo italiano", precio=3500)
        Receta.objects.create(producto=self.italiano, insumo=self.pan, cantidad_por_unidad=1)
        Receta.objects.create(producto=self.italiano, insumo=self.palta, cantidad_por_unidad=Decimal("0.100"))
        Receta.objects.create(producto=self.italiano, insumo=self.tomate, cantidad_por_unidad=Decimal("0.050"))
        self.combo = Producto.objects.create(nombre="Combo 2", precio=6000)
        Receta.objects.create(producto=self.combo, insumo=self.bebida, cantidad_por_unidad=1)
        self.componente = ComponenteCombo.objects.create(producto=self.combo, nombre="Completo", cantidad=2)
        self.componente.opciones.set([self.prod, self.italiano])
        self.salsa = Agregado.objects.create(nombre="Salsa extra", precio=300)
        RecetaAgregado.objects.create(
            agregado=self.salsa, insumo=self.salsa_insumo, cantidad_por_unidad=Decimal("0.100"))

    def pedido_combo(self, cantidad=2):
        configuraciones = [
            [
                {
                    "componente": self.componente.pk, "producto": self.italiano.pk,
                    "omitir": [self.palta.pk],
                    "insumos_extra": [{"insumo": self.tomate.pk, "cantidad": "0.02"}],
                    "agregados": [{"agregado": self.salsa.pk, "cantidad": 1}],
                },
                {
                    "componente": self.componente.pk, "producto": self.prod.pk,
                    "omitir": [], "insumos_extra": [], "agregados": [],
                },
            ],
            [
                {
                    "componente": self.componente.pk, "producto": self.prod.pk,
                    "omitir": [], "insumos_extra": [], "agregados": [],
                },
                {
                    "componente": self.componente.pk, "producto": self.italiano.pk,
                    "omitir": [], "insumos_extra": [], "agregados": [],
                },
            ],
        ][:cantidad]
        return services.crear_pedido(
            self.garzon, "retiro", {"nombre": "Ana"},
            [{"producto": self.combo.pk, "cantidad": cantidad, "configuraciones": configuraciones}],
        )


class ConfiguracionComboTests(CombosBase):
    def test_producto_guarda_componentes_y_opciones_dinamicas(self):
        self.client.force_login(self.admin)
        crear = {
            "nombre": "Combo nuevo", "precio": "7000", "activo": "on",
            **RECETAS_VACIAS, **COMPONENTES_VACIOS,
            "componentes-TOTAL_FORMS": "1",
            "componentes-0-nombre": "Completo",
            "componentes-0-cantidad": "2",
            "componentes-0-opciones": [self.prod.pk, self.italiano.pk],
        }
        respuesta = self.client.post(reverse("producto_crear"), crear)
        self.assertEqual(respuesta.status_code, 302)
        nuevo = Producto.objects.get(nombre="Combo nuevo")
        self.assertEqual(set(nuevo.componentes.get().opciones.values_list("pk", flat=True)),
                         {self.prod.pk, self.italiano.pk})

        respuesta = self.client.get(reverse("producto_editar", args=[self.combo.pk]))
        self.assertContains(respuesta, "Completo italiano")
        self.assertContains(respuesta, "Componentes del combo")

        datos = {
            "nombre": "Combo 2", "precio": "6000", "activo": "on",
            **RECETAS_VACIAS, **COMPONENTES_VACIOS,
            "componentes-TOTAL_FORMS": "1", "componentes-INITIAL_FORMS": "1",
            "componentes-MIN_NUM_FORMS": "0", "componentes-MAX_NUM_FORMS": "1000",
            "componentes-0-id": self.componente.pk,
            "componentes-0-nombre": "Completo", "componentes-0-cantidad": "2",
            "componentes-0-opciones": [self.prod.pk, self.italiano.pk],
        }
        respuesta = self.client.post(reverse("producto_editar", args=[self.combo.pk]), datos)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(
            set(self.componente.opciones.values_list("pk", flat=True)), {self.prod.pk, self.italiano.pk})

    def test_pantalla_de_pedido_entrega_opciones_y_recetas_al_garzon(self):
        self.client.force_login(self.garzon)
        respuesta = self.client.get(reverse("garzon"))
        combo = next(p for p in respuesta.context["productos"] if p["id"] == self.combo.pk)
        self.assertEqual(combo["componentes"][0]["opciones"][0]["nombre"], "Completo")
        italiano = next(o for o in combo["componentes"][0]["opciones"] if o["id"] == self.italiano.pk)
        self.assertEqual({r["nombre"] for r in italiano["receta"]}, {"Pan", "Palta", "Tomate"})
        self.assertContains(respuesta, 'id="datos-insumos"')

    def test_pedido_personaliza_cada_unidad_y_descuenta_recetas_correctas(self):
        pedido = self.pedido_combo()
        self.assertEqual(pedido.total, Decimal("12300"))
        elecciones = list(pedido.detalles.get().elecciones.order_by("combo_indice", "posicion"))
        self.assertEqual(len(elecciones), 4)
        self.assertEqual(elecciones[0].producto, self.italiano)
        self.assertEqual(list(elecciones[0].ingredientes_omitidos.all()), [self.palta])
        self.assertEqual(
            list(InsumoExtraComponenteCombo.objects.filter(eleccion=elecciones[0]).values_list("cantidad", flat=True)),
            [Decimal("0.02")],
        )

        for insumo, esperado in (
            (self.bebida, Decimal("8.00")),
            (self.pan, Decimal("6.00")),
            (self.palta, Decimal("1.90")),
            (self.tomate, Decimal("4.88")),
            (self.salsa_insumo, Decimal("0.90")),
        ):
            insumo.refresh_from_db()
            self.assertEqual(insumo.stock_actual, esperado, insumo.nombre)
        self.assertTrue(MovimientoInventario.objects.filter(
            pedido=pedido, insumo=self.tomate, cantidad=Decimal("0.12")).exists())

    def test_no_permite_quitar_un_componente_que_ya_tiene_pedidos(self):
        self.pedido_combo(cantidad=1)
        receta = self.combo.recetas.get()
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("producto_editar", args=[self.combo.pk]), {
            "nombre": self.combo.nombre, "precio": "6000", "activo": "on",
            "recetas-TOTAL_FORMS": "1", "recetas-INITIAL_FORMS": "1",
            "recetas-MIN_NUM_FORMS": "0", "recetas-MAX_NUM_FORMS": "1000",
            "recetas-0-id": receta.pk, "recetas-0-insumo": receta.insumo_id,
            "recetas-0-cantidad_por_unidad": "1", "recetas-0-producto": self.combo.pk,
            "componentes-TOTAL_FORMS": "1", "componentes-INITIAL_FORMS": "1",
            "componentes-MIN_NUM_FORMS": "0", "componentes-MAX_NUM_FORMS": "99",
            "componentes-0-id": self.componente.pk, "componentes-0-DELETE": "on",
        })
        self.assertRedirects(respuesta, reverse("productos"))
        self.assertTrue(ComponenteCombo.objects.filter(pk=self.componente.pk).exists())
        self.combo.refresh_from_db()
        self.assertEqual(self.combo.precio, 6000)

    def test_rechaza_componentes_ausentes_o_productos_no_permitidos(self):
        with self.assertRaises(services.ErrorNegocio):
            services.crear_pedido(
                self.garzon, "retiro", {"nombre": "Ana"},
                [{"producto": self.combo.pk, "cantidad": 1}],
            )
        configuracion = [[{
            "componente": self.componente.pk, "producto": self.combo.pk,
            "omitir": [], "insumos_extra": [], "agregados": [],
        }]]
        with self.assertRaises(services.ErrorNegocio):
            services.crear_pedido(
                self.garzon, "retiro", {"nombre": "Ana"},
                [{"producto": self.combo.pk, "cantidad": 1, "configuraciones": configuracion}],
            )
        self.assertEqual(Pedido.objects.count(), 0)

    def test_falta_de_stock_en_una_personalizacion_revierte_el_pedido_completo(self):
        self.tomate.stock_actual = Decimal("0.05")
        self.tomate.save(update_fields=["stock_actual"])
        with self.assertRaises(services.ErrorNegocio):
            self.pedido_combo()
        self.assertEqual(Pedido.objects.count(), 0)
        for insumo, esperado in (
            (self.pan, Decimal("10.00")), (self.bebida, Decimal("10.00")),
            (self.tomate, Decimal("0.05")), (self.salsa_insumo, Decimal("1.00")),
        ):
            insumo.refresh_from_db()
            self.assertEqual(insumo.stock_actual, esperado)

    def test_api_y_cocina_muestran_la_personalizacion(self):
        self.client.force_login(self.garzon)
        payload = {
            "canal": "retiro", "datos": {"nombre": "Ana"},
            "items": [{
                "producto": self.combo.pk, "cantidad": 1,
                "configuraciones": [[
                    {"componente": self.componente.pk, "producto": self.prod.pk,
                     "omitir": [], "insumos_extra": [], "agregados": []},
                    {"componente": self.componente.pk, "producto": self.italiano.pk,
                     "omitir": [self.palta.pk], "insumos_extra": [],
                     "agregados": [{"agregado": self.salsa.pk, "cantidad": 1}]},
                ]],
            }],
        }
        respuesta = self.client.post(
            reverse("api_pedido_crear"), json.dumps(payload), content_type="application/json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content)

        self.client.force_login(self.cocina)
        items = self.client.get(reverse("api_comandas")).json()["comandas"][-1]["items"]
        combo = next(item for item in items if item["n"] == "Combo 2")
        self.assertEqual(len(combo["componentes"]), 2)
        italiano = next(c for c in combo["componentes"] if c["producto"] == "Completo italiano")
        self.assertEqual(italiano["quitar"], ["Palta"])
        self.assertEqual(italiano["agregados"][0]["nombre"], "Salsa extra")

    def test_anular_pedido_restituye_stock_de_personalizaciones(self):
        pedido = self.pedido_combo(cantidad=1)
        services.anular_pedido(pedido, self.admin, "Prueba")
        self.tomate.refresh_from_db()
        self.salsa_insumo.refresh_from_db()
        self.assertEqual(self.tomate.stock_actual, Decimal("5.00"))
        self.assertEqual(self.salsa_insumo.stock_actual, Decimal("1.00"))
