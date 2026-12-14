import json
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from . import services
from .models import Agregado, ComponenteCombo, Pedido, Producto, RecetaAgregado, RegistroAuditoria
from .tests import Base

DOMICILIO = {"nombre": "Luis", "telefono": "912345678", "direccion": "Calle 1", "envio": "1500"}


class CarreraTests(Base):
    def test_la_carrera_se_suma_solo_si_la_casilla_esta_marcada(self):
        self.assertEqual(self.pedir("domicilio", {**DOMICILIO, "sumar_envio": True}).total, 4500)
        p = self.pedir("domicilio", {**DOMICILIO, "sumar_envio": False})
        self.assertEqual((p.total, p.costo_envio), (3000, 1500))          # se anota, pero no se cobra en el pedido

    def test_valor_no_valido_se_rechaza(self):
        with self.assertRaises(services.ErrorNegocio):
            self.pedir("domicilio", {**DOMICILIO, "sumar_envio": "false"})

    def test_la_pantalla_trae_la_casilla(self):
        self.client.force_login(self.garzon)
        self.assertContains(self.client.get(reverse("garzon")), 'id="f-dsumar" checked')


class AgregarEnCajaTests(Base):
    def setUp(self):
        super().setUp()
        self.p = self.pedir("retiro", {"nombre": "Ana"})
        self.queso = Agregado.objects.create(nombre="Queso", precio=500)
        RecetaAgregado.objects.create(agregado=self.queso, insumo=self.pan, cantidad_por_unidad=1)

    def agregar(self, cant=1, usuario=None, pk=None, **cuerpo):
        self.client.force_login(usuario or self.cajero)
        cuerpo = cuerpo or {"items": [{"producto": self.prod.pk, "cantidad": cant}]}
        return self.client.post(reverse("api_pedido_agregar", args=[pk or self.p.pk]), json.dumps(cuerpo),
                                content_type="application/json")

    def stock(self):
        self.pan.refresh_from_db()
        return self.pan.stock_actual

    def comandas(self):
        self.client.force_login(self.cocina)
        return self.client.get(reverse("api_comandas")).json()["comandas"]

    def avanzar(self, *estados):
        self.p.refresh_from_db()
        for e in estados:
            services.cambiar_estado_comanda(self.p.comanda, e)

    def test_suma_al_total_y_descuenta_solo_lo_nuevo(self):
        r = self.agregar(items=[{"producto": self.prod.pk, "cantidad": 2}], agregados=[{"agregado": self.queso.pk, "cantidad": 1}])
        self.assertEqual((r.status_code, r.json()["total"]), (200, 3000 + 6000 + 500))
        self.assertEqual(self.stock(), Decimal(10 - 1 - 3))
        self.assertTrue(RegistroAuditoria.objects.filter(accion="pedido_editado_en_caja", usuario=self.cajero).exists())

    def test_solo_un_agregado_suelto(self):
        r = self.agregar(agregados=[{"agregado": self.queso.pk, "cantidad": 1}])
        self.assertEqual((r.status_code, r.json()["total"], self.stock()), (200, 3500, 8))

    def test_combo_descuenta_sus_componentes(self):
        combo = Producto.objects.create(nombre="Combo 2", precio=5500)
        ComponenteCombo.objects.create(combo=combo, nombre="Completo", cantidad=2).opciones.add(self.prod)
        self.assertEqual(self.agregar(items=[{"producto": combo.pk, "cantidad": 1}]).json()["total"], 8500)
        self.assertEqual(self.stock(), 7)

    def test_sin_stock_no_cambia_nada(self):
        self.avanzar("preparacion", "lista")
        self.assertEqual(self.agregar(cant=10).status_code, 400)
        p = Pedido.objects.get(pk=self.p.pk)
        self.assertEqual((p.total, p.detalles.count(), p.estado, p.comanda.estado, self.stock()), (3000, 1, "listo", "lista", 9))

    def test_respeta_la_carrera_no_incluida(self):
        p = self.pedir("domicilio", {**DOMICILIO, "sumar_envio": False})
        self.assertEqual(self.agregar(pk=p.pk).json()["total"], 6000)

    def test_pedido_pagado_vuelve_a_por_cobrar_con_la_diferencia(self):
        services.registrar_pago(self.p, "efectivo", Decimal(3000), self.cajero)
        self.client.force_login(self.cajero)
        r = self.client.get(reverse("caja"))
        self.assertEqual((len(r.context["pendientes"]), len(r.context["cobrados"])), (0, 1))
        self.assertEqual(self.agregar().json()["saldo"], 3000)
        r = self.client.get(reverse("caja"))
        self.assertEqual((len(r.context["pendientes"]), len(r.context["cobrados"])), (1, 0))

    def test_cocina_ve_lo_nuevo_marcado(self):
        self.avanzar("preparacion")
        self.agregar()
        c, = self.comandas()
        self.assertEqual((c["estado"], c["adicional"], [i["nuevo"] for i in c["items"]]), ("preparacion", False, [False, True]))

    def test_comanda_lista_se_reabre_solo_con_lo_nuevo(self):
        self.avanzar("preparacion", "lista")
        Pedido.objects.filter(pk=self.p.pk).update(estado="entregado")
        self.agregar(cant=2)
        c, = self.comandas()
        self.assertEqual((c["estado"], c["adicional"], [i["c"] for i in c["items"]]), ("pendiente", True, [2]))
        p = Pedido.objects.get(pk=self.p.pk)
        self.assertEqual((p.estado, p.sin_preparar()), ("activo", False))      # lo anterior ya se cocinó: no reponer por defecto

    def test_cocina_no_marca_lista_sin_ver_lo_agregado(self):
        self.avanzar("preparacion")
        self.agregar()
        self.client.force_login(self.cocina)
        url = reverse("api_comanda_estado", args=[self.p.comanda.pk])
        mandar = lambda n: self.client.post(url, json.dumps({"estado": "lista", "vistos": n}), content_type="application/json").status_code
        self.assertEqual((mandar(1), mandar(2)), (400, 200))

    def test_anular_repone_tambien_lo_agregado(self):
        self.agregar(cant=2)
        services.anular_pedido(Pedido.objects.get(pk=self.p.pk), self.admin, "error")
        self.assertEqual(self.stock(), 10)
        self.assertEqual(self.agregar().status_code, 400)                      # anulado: ya no admite productos

    def test_datos_no_validos_y_pedido_antiguo(self):
        for cuerpo in ({"items": []}, {"items": "x"}, {"items": [{"producto": 9999, "cantidad": 1}]}, {"items": [{}]}):
            self.assertEqual(self.agregar(**cuerpo).status_code, 400, cuerpo)
        self.assertEqual(self.agregar(pk=9999).status_code, 404)
        Pedido.objects.filter(pk=self.p.pk).update(fecha_hora=timezone.now() - timedelta(days=2))
        self.assertEqual(self.agregar().status_code, 400)
        self.assertEqual(self.stock(), 9)

    def test_solo_cajero_y_admin(self):
        url = reverse("caja_agregar", args=[self.p.pk])
        for u, codigo in ((self.garzon, 403), (self.cocina, 403), (self.cajero, 200), (self.admin, 200)):
            self.assertEqual(self.agregar(usuario=u).status_code, codigo)
            self.assertEqual(self.client.get(url).status_code, codigo)
