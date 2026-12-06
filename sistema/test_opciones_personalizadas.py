"""Productos personalizados dentro de un componente de combo: se crean ahí mismo (nombre + ingredientes) y, al tomar
el pedido, se les puede quitar ingredientes («sin palta») sin que lo quitado se descuente del inventario."""
import json
from decimal import Decimal

from django.urls import reverse

from . import services
from .models import (ComponenteCombo, DetalleComponente, IngredienteOpcion, Insumo, OpcionPersonalizada, Pedido,
                     Producto, Receta)
from .test_combos import CombosBase


class PersonalizadasBase(CombosBase):
    def setUp(self):
        super().setUp()
        self.carne = Insumo.objects.create(nombre="Carne", unidad="kg", stock_actual=5, stock_minimo=0)
        self.mayo = Insumo.objects.create(nombre="Mayonesa", unidad="kg", stock_actual=5, stock_minimo=0)
        # «Combo Churrasco»: un componente «Plato» con 1 producto registrado (Completo as) y 1 personalizado.
        self.churrasco = Producto.objects.create(nombre="Combo Churrasco", precio=6500)
        self.plato = ComponenteCombo.objects.create(combo=self.churrasco, nombre="Plato", cantidad=2)
        self.plato.opciones.set([self.as_])
        self.opc = OpcionPersonalizada.objects.create(componente=self.plato, nombre="Churrasco italiano",
                                                      detalle="Churrasco con palta y tomate")
        for insumo, cant in ((self.pan, "1"), (self.carne, "0.1"), (self.palta, "0.05"), (self.tomate, "0.04"), (self.mayo, "0.02")):
            IngredienteOpcion.objects.create(opcion=self.opc, insumo=insumo, cantidad_por_unidad=Decimal(cant))

    def elegir(self, pos, opcion=None, producto=None, sin=(), agregados=()):
        c = {"grupo": self.plato.pk, "posicion": pos, "sin": [i.pk for i in sin],
             "agregados": [{"agregado": a.pk, "cantidad": n} for a, n in agregados]}
        if opcion is not None:
            c["opcion"] = opcion.pk
        if producto is not None:
            c["producto"] = producto.pk
        return c

    def pedir(self, componentes=None, **kw):
        return self.pedir_combo(componentes, combo=self.churrasco, **kw)


class PedidosConProductoPersonalizadoTests(PersonalizadasBase):
    def test_elegir_el_personalizado_descuenta_sus_ingredientes(self):
        p = self.pedir([self.elegir(1, opcion=self.opc), self.elegir(2, producto=self.as_)])
        self.assertEqual((self.stock(self.carne), self.stock(self.palta), self.stock(self.mayo)),
                         (Decimal("4.9"), Decimal("4.95"), Decimal("4.98")))
        self.assertEqual(self.stock(self.pan), 38)                       # 1 del churrasco + 1 del as
        self.assertEqual(self.stock(self.tomate), Decimal("4.92"))       # 0,04 del churrasco + 0,04 del as
        c1, c2 = DetalleComponente.objects.filter(detalle__pedido=p).order_by("posicion")
        self.assertEqual((c1.opcion_id, c1.producto_id, c1.nombre_elegido), (self.opc.pk, None, "Churrasco italiano"))
        self.assertEqual((c2.opcion_id, c2.producto_id, c2.nombre_elegido), (None, self.as_.pk, "Completo as"))
        self.assertEqual(p.total, 6500)

    def test_al_personalizado_se_le_puede_quitar_la_palta_y_el_tomate(self):
        self.pedir([self.elegir(1, opcion=self.opc, sin=[self.palta, self.tomate]), self.elegir(2, opcion=self.opc)])
        self.assertEqual(self.stock(self.palta), Decimal("4.95"))        # solo la 2ª unidad gasta palta
        self.assertEqual(self.stock(self.tomate), Decimal("4.96"))
        self.assertEqual((self.stock(self.carne), self.stock(self.pan)), (Decimal("4.8"), 38))   # lo demás sí se descuenta

    def test_sin_un_ingrediente_que_la_opcion_no_lleva(self):
        otro = Insumo.objects.create(nombre="Queso", unidad="kg", stock_actual=5, stock_minimo=0)
        antes = (Pedido.objects.count(), self.stock(self.pan))
        with self.assertRaises(services.ErrorNegocio):
            self.pedir([self.elegir(1, opcion=self.opc, sin=[otro])])
        self.assertEqual((Pedido.objects.count(), self.stock(self.pan)), antes)

    def test_si_no_se_personaliza_la_opcion_por_defecto_es_la_primera_registrada(self):
        p = self.pedir()                                                  # sin componentes: ambos quedan por defecto
        self.assertEqual([c.nombre_elegido for c in DetalleComponente.objects.filter(detalle__pedido=p)], ["Completo as", "Completo as"])

    def test_si_solo_hay_personalizados_el_defecto_es_el_primero_de_ellos(self):
        self.plato.opciones.clear()
        p = self.pedir()
        self.assertEqual([c.nombre_elegido for c in DetalleComponente.objects.filter(detalle__pedido=p)], ["Churrasco italiano"] * 2)
        self.assertEqual(self.stock(self.carne), Decimal("4.8"))

    def test_no_se_puede_elegir_una_opcion_de_otro_componente(self):
        otro_combo = Producto.objects.create(nombre="Otro combo", precio=1)
        otro = ComponenteCombo.objects.create(combo=otro_combo, nombre="X", cantidad=1)
        ajena = OpcionPersonalizada.objects.create(componente=otro, nombre="Ajena")
        IngredienteOpcion.objects.create(opcion=ajena, insumo=self.pan, cantidad_por_unidad=1)
        with self.assertRaises(services.ErrorNegocio):
            self.pedir([self.elegir(1, opcion=ajena)])
        self.assertEqual(Pedido.objects.count(), 0)

    def test_producto_y_opcion_a_la_vez_o_ninguno_se_rechazan(self):
        for malo in ({"grupo": self.plato.pk, "posicion": 1, "producto": self.as_.pk, "opcion": self.opc.pk},
                     {"grupo": self.plato.pk, "posicion": 1},
                     {"grupo": self.plato.pk, "posicion": 1, "opcion": "abc"},
                     {"grupo": self.plato.pk, "posicion": 1, "opcion": "1; DROP"}):
            with self.assertRaises(services.ErrorNegocio, msg=repr(malo)):
                self.pedir([malo])
        self.assertEqual(Pedido.objects.count(), 0)

    def test_agregado_en_un_componente_personalizado(self):
        p = self.pedir([self.elegir(1, opcion=self.opc, agregados=[(self.extra, 1)]), self.elegir(2, producto=self.as_)])
        self.assertEqual(p.total, 6500 + 500)
        self.assertEqual(self.stock(self.salsa), Decimal("4.9"))

    def test_sin_stock_de_un_ingrediente_de_la_opcion_no_guarda_nada(self):
        self.carne.stock_actual = Decimal("0.05"); self.carne.save()      # el churrasco necesita 0,1
        with self.assertRaises(services.ErrorNegocio):
            self.pedir([self.elegir(1, opcion=self.opc), self.elegir(2, producto=self.as_)])
        self.assertEqual((Pedido.objects.count(), self.stock(self.pan)), (0, 40))

    def test_anular_repone_exactamente(self):
        p = self.pedir([self.elegir(1, opcion=self.opc, sin=[self.palta]), self.elegir(2, opcion=self.opc)])
        services.anular_pedido(p, self.admin, "error")
        self.assertEqual([self.stock(i) for i in (self.pan, self.carne, self.palta, self.tomate, self.mayo)], [40, 5, 5, 5, 5])

    def test_si_despues_se_borra_la_opcion_el_historial_conserva_el_nombre(self):
        p = self.pedir([self.elegir(1, opcion=self.opc)])
        self.opc.delete()
        c = DetalleComponente.objects.filter(detalle__pedido=p).order_by("posicion").first()
        self.assertEqual((c.opcion_id, c.nombre_elegido), (None, "Churrasco italiano"))
        self.client.force_login(self.cocina)
        item = self.client.get(reverse("api_comandas")).json()["comandas"][0]["items"][0]
        self.assertEqual(item["comp"][0]["n"], "Churrasco italiano")


class ApiYCocinaConPersonalizadosTests(PersonalizadasBase):
    def _api(self, componentes):
        self.client.force_login(self.garzon)
        return self.client.post(reverse("api_pedido_crear"), json.dumps({"canal": "retiro", "datos": {"nombre": "Ana"},
            "items": [{"producto": self.churrasco.pk, "cantidad": 1, "componentes": componentes}]}), content_type="application/json")

    def test_la_pantalla_del_garzon_lista_primero_los_registrados_y_luego_los_personalizados(self):
        self.client.force_login(self.garzon)
        html = self.client.get(reverse("garzon")).content.decode()
        datos = json.loads(html.split('id="datos-productos" type="application/json">')[1].split("</script>")[0])
        (g,) = next(p for p in datos if p["id"] == self.churrasco.pk)["componentes"]
        self.assertEqual([(o["tipo"], o["nombre"]) for o in g["opciones"]], [("p", "Completo as"), ("o", "Churrasco italiano")])
        personalizada = g["opciones"][1]
        self.assertEqual({i["nombre"] for i in personalizada["ingredientes"]}, {"Pan", "Carne", "Palta", "Tomate", "Mayonesa"})

    def test_la_api_acepta_opcion_personalizada_y_la_cocina_la_ve_con_lo_quitado(self):
        r = self._api([self.elegir(1, opcion=self.opc, sin=[self.palta]), self.elegir(2, producto=self.as_)])
        self.assertEqual(r.status_code, 200)
        self.client.force_login(self.cocina)
        c1, c2 = self.client.get(reverse("api_comandas")).json()["comandas"][0]["items"][0]["comp"]
        self.assertEqual((c1["n"], c1["sin"], c1["d"]), ("Churrasco italiano", ["Palta"], "Churrasco con palta y tomate"))
        self.assertEqual({i["n"] for i in c1["ins"]}, {"Pan", "Carne", "Tomate", "Mayonesa"})     # la palta quitada no aparece
        self.assertEqual(c2["n"], "Completo as")

    def test_la_api_rechaza_con_mensaje_un_ingrediente_ajeno(self):
        r = self._api([self.elegir(1, opcion=self.opc, sin=[self.salsa])])
        self.assertEqual(r.status_code, 400)
        self.assertIn("no se puede quitar", r.json()["error"])

    def test_nombres_hostiles_de_una_opcion_salen_como_texto_en_la_cocina(self):
        xss = '<img src=x onerror=alert("XSS-7731")>'
        self.opc.nombre = xss; self.opc.save()
        self._api([self.elegir(1, opcion=self.opc)])
        self.client.force_login(self.cocina)
        r = self.client.get(reverse("api_comandas"))
        self.assertTrue(r["Content-Type"].startswith("application/json"))
        self.assertEqual(r.json()["comandas"][0]["items"][0]["comp"][0]["n"], xss)


class AdministracionDePersonalizadosTests(PersonalizadasBase):
    def post_combo(self, url, componentes, nombre="Combo 3", precio="7500", inicial=0):
        datos = {"nombre": nombre, "precio": precio, "detalle": "", "activo": "on",
                 "recetas-TOTAL_FORMS": "0", "recetas-INITIAL_FORMS": "0", "recetas-MIN_NUM_FORMS": "0", "recetas-MAX_NUM_FORMS": "1000",
                 "componentes-TOTAL_FORMS": str(len(componentes)), "componentes-INITIAL_FORMS": str(inicial),
                 "componentes-MIN_NUM_FORMS": "0", "componentes-MAX_NUM_FORMS": "1000"}
        for i, c in enumerate(componentes):
            datos[f"componentes-{i}-nombre"] = c.get("nombre", "Plato")
            datos[f"componentes-{i}-cantidad"] = c.get("cantidad", "1")
            datos[f"componentes-{i}-opciones"] = [p.pk for p in c.get("opciones", [])]
            if c.get("id"):
                datos[f"componentes-{i}-id"] = c["id"]
                datos[f"componentes-{i}-combo"] = c["combo"]
            for j, p in enumerate(c.get("pers", [])):
                base = f"componentes-{i}-pers-{j}"
                datos[f"{base}-nombre"] = p["nombre"]
                datos[f"{base}-detalle"] = p.get("detalle", "")
                if p.get("id"):
                    datos[f"{base}-id"] = p["id"]
                datos[f"{base}-ing_insumo"] = [getattr(i_, "pk", i_) for i_, _ in p["ing"]]
                datos[f"{base}-ing_cantidad"] = [c_ for _, c_ in p["ing"]]
        self.client.force_login(self.admin)
        return self.client.post(url, datos)

    CHURRASCO = {"nombre": "Churrasco italiano", "detalle": "Con palta", "ing": []}

    def pers(self, nombre="Churrasco italiano", ing=None, **extra):
        return {"nombre": nombre, "ing": ing if ing is not None else [(self.pan, "1"), (self.palta, "0,05")], **extra}

    def test_crear_un_combo_con_productos_personalizados(self):
        r = self.post_combo(reverse("producto_crear"), [{"nombre": "Plato", "cantidad": "2", "pers": [
            self.pers(ing=[(self.pan, "1"), (self.carne, "0,1"), (self.palta, "0,05")]), self.pers("Lomito", ing=[(self.pan, "1")])]}])
        self.assertEqual(r.status_code, 302)
        g = Producto.objects.get(nombre="Combo 3").componentes.get()
        self.assertEqual([o.nombre for o in g.personalizadas.all()], ["Churrasco italiano", "Lomito"])
        self.assertEqual({(i.insumo.nombre, i.cantidad_por_unidad) for i in g.personalizadas.first().ingredientes.all()},
                         {("Pan", Decimal("1")), ("Carne", Decimal("0.1")), ("Palta", Decimal("0.05"))})

    def test_un_componente_puede_mezclar_registrados_y_personalizados(self):
        r = self.post_combo(reverse("producto_crear"), [{"opciones": [self.as_], "pers": [self.pers()]}])
        self.assertEqual(r.status_code, 302)
        g = Producto.objects.get(nombre="Combo 3").componentes.get()
        self.assertEqual(([o.nombre for o in g.opciones.all()], g.personalizadas.count()), (["Completo as"], 1))

    def test_un_componente_sin_ninguna_opcion_se_rechaza(self):
        r = self.post_combo(reverse("producto_crear"), [{"opciones": [], "pers": []}])
        self.assertContains(r, "necesita al menos una opción")
        self.assertFalse(Producto.objects.filter(nombre="Combo 3").exists())

    def test_filas_en_blanco_se_ignoran(self):
        r = self.post_combo(reverse("producto_crear"), [{"opciones": [self.as_], "pers": [
            {"nombre": "", "ing": [("", "")]}, self.pers()]}])
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Producto.objects.get(nombre="Combo 3").componentes.get().personalizadas.count(), 1)

    def test_validaciones_de_un_producto_personalizado(self):
        casos = {
            "sin nombre": self.pers(""),
            "sin ingredientes": self.pers(ing=[]),
            "insumo sin elegir": self.pers(ing=[("", "1")]),
            "insumo inexistente": self.pers(ing=[(99999, "1")]),
            "insumo texto": self.pers(ing=[("abc", "1")]),
            "nombre repetido": None,
        }
        for nombre, pers in casos.items():
            if pers is None:
                pers_lista = [self.pers("Igual"), self.pers("igual")]
            else:
                pers_lista = [pers]
            r = self.post_combo(reverse("producto_crear"), [{"opciones": [self.as_], "pers": pers_lista}])
            self.assertEqual(r.status_code, 200, nombre)
        self.assertFalse(Producto.objects.filter(nombre="Combo 3").exists())

    def test_cantidad_de_ingrediente_solo_numeros_mayores_que_cero(self):
        for malo in ("abc", "0", "-1", "1e3", "1,2345", "$5", "1.0.0", "NaN", ""):
            r = self.post_combo(reverse("producto_crear"), [{"opciones": [self.as_], "pers": [self.pers(ing=[(self.pan, malo)])]}])
            self.assertEqual(r.status_code, 200, repr(malo))
        r = self.post_combo(reverse("producto_crear"), [{"opciones": [self.as_], "pers": [self.pers(ing=[(self.pan, "0,001")])]}])
        self.assertEqual(r.status_code, 302)

    def test_insumo_repetido_en_un_producto_se_rechaza(self):
        r = self.post_combo(reverse("producto_crear"), [{"opciones": [self.as_], "pers": [self.pers(ing=[(self.pan, "1"), (self.pan, "2")])]}])
        self.assertContains(r, "está repetido")

    def test_al_fallar_el_formulario_conserva_lo_que_escribio_la_persona(self):
        r = self.post_combo(reverse("producto_crear"), [{"opciones": [self.as_], "pers": [
            self.pers("Mi churrasco", ing=[(self.carne, "abc")])]}])
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        self.assertIn('value="Mi churrasco"', html)
        self.assertIn('value="abc"', html)
        self.assertIn(f'<option value="{self.carne.pk}" selected>', html)

    def test_editar_cambia_cantidades_conserva_la_opcion_y_quita_las_omitidas(self):
        self.post_combo(reverse("producto_crear"), [{"opciones": [self.as_], "pers": [self.pers("Uno"), self.pers("Dos", ing=[(self.pan, "2")])]}])
        combo = Producto.objects.get(nombre="Combo 3"); g = combo.componentes.get()
        uno, dos = g.personalizadas.all()
        base = {"nombre": "Plato", "opciones": [self.as_], "id": g.pk, "combo": combo.pk}
        # solo cambia una cantidad de «Uno» y se omite «Dos»: debe actualizar (no ignorar) y borrar la omitida
        r = self.post_combo(reverse("producto_editar", args=[combo.pk]), [{**base, "pers": [
            {"id": uno.pk, "nombre": "Uno", "ing": [(self.pan, "3"), (self.palta, "0,05")]}]}], nombre="Combo 3", inicial=1)
        self.assertEqual(r.status_code, 302)
        uno2 = g.personalizadas.get()
        self.assertEqual(uno2.pk, uno.pk)                                  # misma opción (se conserva su identidad)
        self.assertEqual({(i.insumo.nombre, i.cantidad_por_unidad) for i in uno2.ingredientes.all()},
                         {("Pan", Decimal("3")), ("Palta", Decimal("0.05"))})
        self.assertFalse(OpcionPersonalizada.objects.filter(pk=dos.pk).exists())

    def test_cambiar_solo_un_ingrediente_se_detecta_como_cambio(self):
        """El componente no cambia de nada más: si no se detectara el cambio, la edición se perdería sin avisar."""
        self.post_combo(reverse("producto_crear"), [{"opciones": [self.as_], "pers": [self.pers("Uno", ing=[(self.pan, "1")])]}])
        combo = Producto.objects.get(nombre="Combo 3"); g = combo.componentes.get(); uno = g.personalizadas.get()
        self.post_combo(reverse("producto_editar", args=[combo.pk]), [{"nombre": "Plato", "opciones": [self.as_], "id": g.pk,
            "combo": combo.pk, "pers": [{"id": uno.pk, "nombre": "Uno", "ing": [(self.pan, "9")]}]}], inicial=1)
        self.assertEqual(uno.ingredientes.get().cantidad_por_unidad, Decimal("9"))

    def test_editar_y_no_tocar_los_personalizados_los_deja_igual(self):
        combo = self.churrasco; g = self.plato
        r = self.post_combo(reverse("producto_editar", args=[combo.pk]), [{"nombre": "Plato", "cantidad": "2", "opciones": [self.as_], "id": g.pk,
            "combo": combo.pk, "pers": [{"id": self.opc.pk, "nombre": "Churrasco italiano", "detalle": "Churrasco con palta y tomate",
            "ing": [(i.insumo_id, format(i.cantidad_por_unidad.normalize(), "f")) for i in self.opc.ingredientes.all()]}]}],
            nombre="Combo Churrasco", precio="6500", inicial=1)
        self.assertEqual(r.status_code, 302)
        self.assertEqual((OpcionPersonalizada.objects.get(pk=self.opc.pk).ingredientes.count()), 5)

    def test_el_formulario_de_edicion_muestra_los_personalizados_existentes(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse("producto_editar", args=[self.churrasco.pk])).content.decode()
        self.assertIn('value="Churrasco italiano"', html)
        self.assertIn(f'name="componentes-0-pers-0-id" value="{self.opc.pk}"', html)
        self.assertEqual(html.count('name="componentes-0-pers-0-ing_insumo"'), 5)          # sus 5 ingredientes
        self.assertIn(f'<option value="{self.carne.pk}" selected>', html)
        for esperado in ('data-accion="pers"', 'data-accion="ing"', 'data-accion="quitar-pers"', 'id="insumos-opciones"'):
            self.assertIn(esperado, html)

    def test_la_lista_muestra_los_productos_a_mano(self):
        self.client.force_login(self.admin)
        self.assertIn("Churrasco italiano (a mano)", self.client.get(reverse("productos")).content.decode())

    def test_nombres_hostiles_se_escapan_en_el_formulario_y_la_lista(self):
        xss = '<img src=x onerror=alert("XSS-7731")>'
        self.opc.nombre = xss; self.opc.detalle = xss; self.opc.save()
        self.client.force_login(self.admin)
        for url in (reverse("producto_editar", args=[self.churrasco.pk]), reverse("productos")):
            html = self.client.get(url).content.decode()
            self.assertNotIn('<img src=x onerror', html, url)
            self.assertIn("&lt;img src=x onerror", html, url)

    def test_quitar_el_componente_borra_sus_productos_personalizados(self):
        self.client.force_login(self.admin)
        datos = {"nombre": "Combo Churrasco", "precio": "6500", "detalle": "", "activo": "on",
                 "recetas-TOTAL_FORMS": "0", "recetas-INITIAL_FORMS": "0", "recetas-MIN_NUM_FORMS": "0", "recetas-MAX_NUM_FORMS": "1000",
                 "componentes-TOTAL_FORMS": "1", "componentes-INITIAL_FORMS": "1", "componentes-MIN_NUM_FORMS": "0", "componentes-MAX_NUM_FORMS": "1000",
                 "componentes-0-id": self.plato.pk, "componentes-0-combo": self.churrasco.pk, "componentes-0-nombre": "Plato",
                 "componentes-0-cantidad": "2", "componentes-0-opciones": [self.as_.pk], "componentes-0-DELETE": "on"}
        self.assertEqual(self.client.post(reverse("producto_editar", args=[self.churrasco.pk]), datos).status_code, 302)
        self.assertFalse(OpcionPersonalizada.objects.filter(pk=self.opc.pk).exists())

    def test_no_se_puede_eliminar_un_insumo_usado_por_un_producto_personalizado(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("insumo_eliminar", args=[self.carne.pk]), follow=True)
        self.assertTrue(Insumo.objects.filter(pk=self.carne.pk).exists())
