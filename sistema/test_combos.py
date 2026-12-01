"""Combos: «Combo 2» = 2 completos (de 2 tipos posibles) y cada componente se edita por separado.
Un combo de 5 completos funciona igual: cada uno de los 5 se personaliza de forma independiente."""
import json
from decimal import Decimal

from django.urls import reverse

from . import services
from .models import (ComponenteCombo, DetalleAgregado, DetalleComponente, Insumo, InsumoExtraComponente,
                     MovimientoInventario, Pedido, Producto, Receta, RecetaAgregado)
from .test_personalizacion import PersonalizacionBase


class CombosBase(PersonalizacionBase):
    def setUp(self):
        super().setUp()
        # self.prod = «Completo» (pan 1 + palta 0,05). Se agrega «Completo as» (pan 1 + tomate 0,04) y los combos.
        self.as_ = Producto.objects.create(nombre="Completo as", precio=2800)
        Receta.objects.create(producto=self.as_, insumo=self.pan, cantidad_por_unidad=1)
        Receta.objects.create(producto=self.as_, insumo=self.tomate, cantidad_por_unidad=Decimal("0.040"))
        self.combo = Producto.objects.create(nombre="Combo 2", precio=5500)
        self.grupo = ComponenteCombo.objects.create(combo=self.combo, nombre="Completo", cantidad=2)
        self.grupo.opciones.set([self.prod, self.as_])
        self.pan.stock_actual = 40; self.pan.save()
        self.palta.stock_actual = 5; self.palta.save()
        self.tomate.stock_actual = 5; self.tomate.save()
        self.salsa.stock_actual = 5; self.salsa.save()

    def comp(self, pos, producto=None, sin=(), agregados=(), grupo=None, insumos_extra=()):
        return {"grupo": (grupo or self.grupo).pk, "posicion": pos, "producto": (producto or self.prod).pk,
                "sin": [i.pk for i in sin],
                "insumos_extra": [{"insumo": i.pk, "cantidad": n} for i, n in insumos_extra],
                "agregados": [{"agregado": a.pk, "cantidad": n} for a, n in agregados]}

    def pedir_combo(self, componentes=None, cantidad=1, combo=None, **linea):
        item = {"producto": (combo or self.combo).pk, "cantidad": cantidad, **linea}
        if componentes is not None:
            item["componentes"] = componentes
        return services.crear_pedido(self.garzon, "retiro", {"nombre": "Ana"}, [item])

    def combo5(self):
        c5 = Producto.objects.create(nombre="Combo 5", precio=12000)
        g5 = ComponenteCombo.objects.create(combo=c5, nombre="Completo", cantidad=5)
        g5.opciones.set([self.prod, self.as_])
        return c5, g5


class DescuentoPorComponenteTests(CombosBase):
    def test_combo_sin_personalizar_descuenta_los_dos_completos(self):
        p = self.pedir_combo()
        self.assertEqual(p.total, 5500)
        self.assertEqual((self.stock(self.pan), self.stock(self.palta)), (38, Decimal("4.90")))
        self.assertEqual(list(DetalleComponente.objects.filter(detalle__pedido=p).values_list("posicion", "producto_id")),
                         [(1, self.prod.pk), (2, self.prod.pk)])

    def test_cada_completo_se_edita_por_separado(self):
        """Completo 1 sin palta; Completo 2 normal: solo el segundo gasta palta."""
        p = self.pedir_combo([self.comp(1, sin=[self.palta]), self.comp(2)])
        self.assertEqual((self.stock(self.pan), self.stock(self.palta)), (38, Decimal("4.95")))
        c1, c2 = DetalleComponente.objects.filter(detalle__pedido=p).order_by("posicion")
        self.assertEqual([i.nombre for i in c1.sin_insumos.all()], ["Palta"])
        self.assertEqual(list(c2.sin_insumos.all()), [])

    def test_los_dos_completos_pueden_ser_distintos(self):
        """Completo 1 italiano normal (usa palta) y Completo 2 «as» (usa tomate, no palta)."""
        p = self.pedir_combo([self.comp(1), self.comp(2, producto=self.as_)])
        self.assertEqual((self.stock(self.palta), self.stock(self.tomate)), (Decimal("4.95"), Decimal("4.96")))
        self.assertEqual(p.total, 5500)                                   # el combo tiene precio fijo
        self.assertEqual([c.producto.nombre for c in DetalleComponente.objects.filter(detalle__pedido=p)], ["Completo", "Completo as"])

    def test_agregado_solo_para_un_componente(self):
        p = self.pedir_combo([self.comp(1), self.comp(2, agregados=[(self.extra, 1)])])
        self.assertEqual(p.total, 5500 + 500)
        self.assertEqual(self.stock(self.salsa), Decimal("4.9"))
        da = DetalleAgregado.objects.get(pedido=p)
        self.assertEqual((da.componente.posicion, da.cantidad), (2, 1))   # quedó ligado al Completo 2, no al otro

    def test_insumo_extra_se_guarda_y_descuenta_por_cada_combo(self):
        p = self.pedir_combo(
            [self.comp(1, insumos_extra=[(self.tomate, "0.02")]), self.comp(2)], cantidad=2)
        extra = InsumoExtraComponente.objects.get(componente__detalle__pedido=p)
        movimiento = MovimientoInventario.objects.get(pedido=p, insumo=self.tomate)
        self.assertEqual((extra.componente.posicion, extra.cantidad), (1, Decimal("0.02")))
        self.assertEqual((movimiento.cantidad, self.stock(self.tomate)), (Decimal("0.04"), Decimal("4.96")))
        self.assertEqual(p.total, 11000)

    def test_varios_combos_en_una_linea_multiplican_por_cada_uno(self):
        self.pedir_combo([self.comp(1, sin=[self.palta]), self.comp(2)], cantidad=2)
        self.assertEqual((self.stock(self.pan), self.stock(self.palta)), (36, Decimal("4.90")))   # 4 panes; palta solo en el Completo 2 (2 combos)

    def test_agregado_de_componente_en_varios_combos(self):
        p = self.pedir_combo([self.comp(1, agregados=[(self.extra, 2)]), self.comp(2)], cantidad=3)
        self.assertEqual(p.total, 3 * (5500 + 2 * 500))
        self.assertEqual(DetalleAgregado.objects.get(pedido=p).cantidad, 6)           # 2 por combo x 3 combos
        self.assertEqual(self.stock(self.salsa), Decimal("4.4"))

    def test_combo_de_5_completos_se_edita_uno_por_uno(self):
        c5, g5 = self.combo5()
        cs = [self.comp(n, grupo=g5) for n in range(1, 6)]
        cs[1] = self.comp(2, grupo=g5, sin=[self.palta])
        cs[3] = self.comp(4, grupo=g5, sin=[self.palta], agregados=[(self.extra, 1)])
        cs[4] = self.comp(5, grupo=g5, producto=self.as_)
        p = self.pedir_combo(cs, combo=c5)
        partes = list(DetalleComponente.objects.filter(detalle__pedido=p).order_by("posicion"))
        self.assertEqual([x.posicion for x in partes], [1, 2, 3, 4, 5])
        self.assertEqual([bool(x.sin_insumos.count()) for x in partes], [False, True, False, True, False])
        self.assertEqual([x.producto_id for x in partes], [self.prod.pk] * 4 + [self.as_.pk])
        self.assertEqual(p.total, 12000 + 500)
        # palta: solo los componentes 1 y 3 la gastan (el 2 y el 4 van sin palta; el 5 es «as»)
        self.assertEqual(self.stock(self.palta), Decimal("4.90"))
        self.assertEqual((self.stock(self.pan), self.stock(self.tomate)), (35, Decimal("4.96")))

    def test_la_receta_propia_del_combo_se_suma_a_la_de_los_componentes(self):
        bebida = Insumo.objects.create(nombre="Bebida", unidad="un", stock_actual=10, stock_minimo=0)
        Receta.objects.create(producto=self.combo, insumo=bebida, cantidad_por_unidad=1)
        self.pedir_combo([self.comp(1), self.comp(2)], cantidad=2)
        self.assertEqual((self.stock(bebida), self.stock(self.pan)), (8, 36))

    def test_anular_repone_exactamente_lo_que_se_descontó(self):
        p = self.pedir_combo([
            self.comp(1, sin=[self.palta], insumos_extra=[(self.tomate, "0.02")]),
            self.comp(2, producto=self.as_, agregados=[(self.extra, 1)]),
        ])
        services.anular_pedido(p, self.admin, "error")
        self.assertEqual((self.stock(self.pan), self.stock(self.palta), self.stock(self.tomate), self.stock(self.salsa)), (40, 5, 5, 5))

    def test_sin_stock_en_un_componente_no_guarda_nada(self):
        self.palta.stock_actual = Decimal("0.07"); self.palta.save()          # los dos completos necesitan 0,10
        antes = (Pedido.objects.count(), DetalleComponente.objects.count())
        with self.assertRaises(services.ErrorNegocio):
            self.pedir_combo([self.comp(1), self.comp(2)])
        self.assertEqual((Pedido.objects.count(), DetalleComponente.objects.count()), antes)
        self.assertEqual(self.stock(self.pan), 40)
        self.pedir_combo([self.comp(1, sin=[self.palta]), self.comp(2)])       # quitando una palta, sí alcanza
        self.assertEqual(self.stock(self.palta), Decimal("0.02"))

    def test_sin_stock_para_insumo_extra_revierte_el_pedido(self):
        self.tomate.stock_actual = Decimal("0.03"); self.tomate.save()
        with self.assertRaises(services.ErrorNegocio):
            self.pedir_combo([self.comp(1, insumos_extra=[(self.tomate, "0.02")]), self.comp(2)], cantidad=2)
        self.assertEqual((Pedido.objects.count(), self.stock(self.pan), self.stock(self.tomate)),
                         (0, Decimal("40.00"), Decimal("0.03")))


class ValidacionDeComponentesTests(CombosBase):
    def assertRechaza(self, componentes, **kw):
        antes = (Pedido.objects.count(), DetalleComponente.objects.count(), self.stock(self.pan))
        with self.assertRaises(services.ErrorNegocio, msg=repr(componentes)):
            self.pedir_combo(componentes, **kw)
        self.assertEqual((Pedido.objects.count(), DetalleComponente.objects.count(), self.stock(self.pan)), antes)

    def test_producto_que_no_es_opcion_del_combo(self):
        otro = Producto.objects.create(nombre="Hamburguesa", precio=4500)
        self.assertRechaza([self.comp(1, producto=otro), self.comp(2)])

    def test_producto_inactivo_no_se_puede_elegir(self):
        self.as_.activo = False; self.as_.save()
        self.assertRechaza([self.comp(1, producto=self.as_), self.comp(2)])

    def test_ingrediente_que_el_componente_no_lleva(self):
        self.assertRechaza([self.comp(1, sin=[self.tomate]), self.comp(2)])                       # «Completo» no lleva tomate
        self.pedir_combo([self.comp(1, producto=self.as_, sin=[self.tomate]), self.comp(2)])      # pero «as» sí lo lleva

    def test_posiciones_o_grupos_inexistentes_o_repetidos(self):
        self.assertRechaza([self.comp(3), self.comp(1)])                                          # no hay «Completo 3» en un combo de 2
        self.assertRechaza([self.comp(1), self.comp(1)])                                          # repetido
        self.assertRechaza([{**self.comp(1), "grupo": 99999}])
        self.assertRechaza([self.comp(0)])

    def test_datos_mal_formados(self):
        for malo in ("texto", [1, 2], [{"grupo": "a", "posicion": 1, "producto": 1}], [{"grupo": 1}],
                     [{**self.comp(1), "sin": "palta"}], [{**self.comp(1), "producto": "1; DROP"}],
                     [{**self.comp(1), "agregados": [{"agregado": "x", "cantidad": 1}]}]):
            self.assertRechaza(malo)

    def test_insumos_extra_invalidos_o_duplicados_se_rechazan(self):
        malos = (
            "tomate",
            [{"insumo": self.tomate.pk, "cantidad": "abc"}],
            [{"insumo": self.tomate.pk, "cantidad": "0"}],
            [{"insumo": self.tomate.pk, "cantidad": "100"}],
            [{"insumo": self.tomate.pk, "cantidad": "0.001"}],
            [{"insumo": 99999, "cantidad": "1"}],
            [{"insumo": self.tomate.pk, "cantidad": "1"}, {"insumo": self.tomate.pk, "cantidad": "2"}],
        )
        for extras in malos:
            with self.subTest(extras=extras):
                self.assertRechaza([{**self.comp(1), "insumos_extra": extras}, self.comp(2)])
        self.assertRechaza([
            self.comp(1, sin=[self.palta], insumos_extra=[(self.palta, "0.01")]),
            self.comp(2),
        ])

    def test_componentes_en_un_producto_que_no_es_combo(self):
        with self.assertRaises(services.ErrorNegocio):
            services.crear_pedido(self.garzon, "retiro", {"nombre": "Ana"},
                                  [{"producto": self.prod.pk, "cantidad": 1, "componentes": [self.comp(1)]}])
        self.assertEqual(Pedido.objects.count(), 0)

    def test_combo_sin_productos_disponibles(self):
        self.grupo.opciones.clear()
        self.assertRechaza(None)

    def test_los_componentes_que_faltan_quedan_por_defecto(self):
        p = self.pedir_combo([self.comp(2, producto=self.as_)])                                   # solo se envió el 2
        self.assertEqual([c.producto_id for c in DetalleComponente.objects.filter(detalle__pedido=p)], [self.prod.pk, self.as_.pk])


class ApiCocinaYPantallaTests(CombosBase):
    def _api(self, items):
        self.client.force_login(self.garzon)
        return self.client.post(reverse("api_pedido_crear"), json.dumps(
            {"canal": "retiro", "datos": {"nombre": "Ana"}, "items": items}), content_type="application/json")

    def test_la_api_acepta_un_combo_con_componentes(self):
        r = self._api([{"producto": self.combo.pk, "cantidad": 1,
                        "componentes": [self.comp(1, sin=[self.palta]), self.comp(2, producto=self.as_)]}])
        self.assertEqual((r.status_code, r.json()["total"]), (200, 5500))

    def test_la_api_rechaza_un_componente_invalido_con_mensaje(self):
        r = self._api([{"producto": self.combo.pk, "cantidad": 1, "componentes": [self.comp(1, sin=[self.tomate])]}])
        self.assertEqual(r.status_code, 400)
        self.assertIn("no se puede quitar", r.json()["error"])

    def test_la_cocina_ve_cada_componente_por_separado(self):
        self._api([{"producto": self.combo.pk, "cantidad": 1, "componentes": [
            self.comp(1, sin=[self.palta]), self.comp(2, producto=self.as_, agregados=[(self.extra, 2)])]}])
        self.client.force_login(self.cocina)
        item = self.client.get(reverse("api_comandas")).json()["comandas"][0]["items"][0]
        self.assertEqual((item["n"], item["sin"], item["ag"]), ("Combo 2", [], []))      # lo suyo va en cada componente
        c1, c2 = item["comp"]
        self.assertEqual((c1["g"], c1["pos"], c1["n"], c1["sin"], c1["ag"]), ("Completo", 1, "Completo", ["Palta"], []))
        self.assertEqual({i["n"] for i in c1["ins"]}, {"Pan"})                           # la palta quitada no aparece como usada
        self.assertEqual((c2["pos"], c2["n"], c2["sin"], c2["ag"]), (2, "Completo as", [], [{"n": "Salsa verde", "c": 2}]))
        self.assertEqual({i["n"] for i in c2["ins"]}, {"Pan", "Tomate"})

    def test_la_cocina_ve_el_insumo_extra_con_cantidad_total_y_unidad(self):
        r = self._api([{"producto": self.combo.pk, "cantidad": 2, "componentes": [
            self.comp(1, insumos_extra=[(self.tomate, "0.02")]), self.comp(2)]}])
        self.assertEqual(r.status_code, 200, r.content)
        self.client.force_login(self.cocina)
        item = self.client.get(reverse("api_comandas")).json()["comandas"][0]["items"][0]
        self.assertEqual(item["comp"][0]["insumos_extra"], [{"n": "Tomate", "c": "0.04", "u": "kg"}])
        self.assertEqual(item["comp"][1]["insumos_extra"], [])

    def test_los_agregados_de_componentes_no_se_duplican_como_sueltos(self):
        self._api([{"producto": self.combo.pk, "cantidad": 1, "componentes": [self.comp(1, agregados=[(self.extra, 1)])]}])
        self.client.force_login(self.cocina)
        items = self.client.get(reverse("api_comandas")).json()["comandas"][0]["items"]
        self.assertEqual(len(items), 1)

    def test_la_pantalla_del_garzon_describe_el_combo_y_sus_opciones(self):
        self.client.force_login(self.garzon)
        html = self.client.get(reverse("garzon")).content.decode()
        datos = json.loads(html.split('id="datos-productos" type="application/json">')[1].split("</script>")[0])
        combo = next(p for p in datos if p["id"] == self.combo.pk)
        (g,) = combo["componentes"]
        self.assertEqual((g["nombre"], g["cantidad"]), ("Completo", 2))
        self.assertEqual({o["nombre"] for o in g["opciones"]}, {"Completo", "Completo as"})
        por_nombre = {o["nombre"]: {i["nombre"] for i in o["ingredientes"]} for o in g["opciones"]}
        self.assertEqual(por_nombre["Completo as"], {"Pan", "Tomate"})
        self.assertEqual(next(p for p in datos if p["id"] == self.prod.pk)["componentes"], [])   # un producto normal no trae componentes
        datos_insumos = json.loads(html.split('id="datos-insumos" type="application/json">')[1].split("</script>")[0])
        self.assertIn({"id": self.tomate.pk, "nombre": "Tomate", "unidad": "kg"}, datos_insumos)

    def test_nombres_hostiles_en_un_componente_salen_como_texto(self):
        xss = '<img src=x onerror=alert("XSS-7731")>'
        self.as_.nombre = xss; self.as_.save()
        self._api([{"producto": self.combo.pk, "cantidad": 1, "componentes": [self.comp(1, producto=self.as_)]}])
        self.client.force_login(self.cocina)
        r = self.client.get(reverse("api_comandas"))
        self.assertTrue(r["Content-Type"].startswith("application/json"))
        self.assertEqual(r.json()["comandas"][0]["items"][0]["comp"][0]["n"], xss)


class AdministracionDeCombosTests(CombosBase):
    BASE = {"nombre": "Combo 3", "precio": "7500", "detalle": "", "activo": "on",
            "recetas-TOTAL_FORMS": "0", "recetas-INITIAL_FORMS": "0", "recetas-MIN_NUM_FORMS": "0", "recetas-MAX_NUM_FORMS": "1000"}

    def _post(self, url, comps, **extra):
        datos = {**self.BASE, **extra, "componentes-TOTAL_FORMS": str(len(comps)), "componentes-INITIAL_FORMS": "0",
                 "componentes-MIN_NUM_FORMS": "0", "componentes-MAX_NUM_FORMS": "1000"}
        for i, (nombre, cantidad, opciones) in enumerate(comps):
            datos[f"componentes-{i}-nombre"] = nombre
            datos[f"componentes-{i}-cantidad"] = cantidad
            datos[f"componentes-{i}-opciones"] = [o.pk for o in opciones]
        self.client.force_login(self.admin)
        return self.client.post(url, datos)

    def test_crear_un_combo_con_componentes(self):
        r = self._post(reverse("producto_crear"), [("Completo", "5", [self.prod, self.as_])])
        self.assertEqual(r.status_code, 302)
        c = Producto.objects.get(nombre="Combo 3")
        (g,) = c.componentes.all()
        self.assertEqual((g.nombre, g.cantidad, {o.pk for o in g.opciones.all()}), ("Completo", 5, {self.prod.pk, self.as_.pk}))

    def test_cantidad_solo_numeros_enteros_de_1_a_20(self):
        for malo in ("abc", "0", "21", "1e1", "-2", "2,5", "$3", ""):
            r = self._post(reverse("producto_crear"), [("Completo", malo, [self.prod])])
            self.assertEqual(r.status_code, 200, repr(malo))
        self.assertFalse(Producto.objects.filter(nombre="Combo 3").exists())

    def test_exige_al_menos_un_producto_elegible_y_limita_el_total(self):
        self.assertEqual(self._post(reverse("producto_crear"), [("Completo", "2", [])]).status_code, 200)
        r = self._post(reverse("producto_crear"), [("Completo", "15", [self.prod]), ("Otro", "10", [self.as_])])
        self.assertContains(r, "máximo 20")
        self.assertFalse(Producto.objects.filter(nombre="Combo 3").exists())

    def test_un_combo_no_puede_llevar_otro_combo_ni_a_si_mismo(self):
        r = self._post(reverse("producto_crear"), [("Combo", "1", [self.combo])])
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Producto.objects.filter(nombre="Combo 3").exists())
        r = self._post(reverse("producto_editar", args=[self.combo.pk]), [("Completo", "2", [self.combo])], nombre="Combo 2", precio="5500")
        self.assertEqual(r.status_code, 200)

    def test_un_producto_que_es_opcion_de_un_combo_no_puede_ser_combo(self):
        r = self._post(reverse("producto_editar", args=[self.prod.pk]), [("Parte", "1", [self.as_])], nombre="Completo", precio="3000")
        self.assertContains(r, "no puede ser a la vez un combo")

    def test_formularios_antiguos_sin_datos_de_componentes_no_los_borran(self):
        self.client.force_login(self.admin)
        datos = {k: v for k, v in self.BASE.items()} | {"nombre": "Combo 2", "precio": "5600"}
        r = self.client.post(reverse("producto_editar", args=[self.combo.pk]), datos)
        self.assertEqual(r.status_code, 302)
        self.combo.refresh_from_db()
        self.assertEqual((self.combo.precio, self.combo.componentes.count()), (5600, 1))

    def test_se_pueden_quitar_componentes(self):
        self.client.force_login(self.admin)
        datos = {**self.BASE, "nombre": "Combo 2", "precio": "5500", "componentes-TOTAL_FORMS": "1", "componentes-INITIAL_FORMS": "1",
                 "componentes-MIN_NUM_FORMS": "0", "componentes-MAX_NUM_FORMS": "1000", "componentes-0-id": self.grupo.pk,
                 "componentes-0-combo": self.combo.pk, "componentes-0-nombre": "Completo", "componentes-0-cantidad": "2",
                 "componentes-0-opciones": [self.prod.pk], "componentes-0-DELETE": "on"}
        self.assertEqual(self.client.post(reverse("producto_editar", args=[self.combo.pk]), datos).status_code, 302)
        self.assertEqual(self.combo.componentes.count(), 0)

    def test_no_se_puede_eliminar_un_producto_que_es_opcion_de_un_combo(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("producto_eliminar", args=[self.as_.pk]), follow=True)
        self.assertContains(r, "es una opción del combo")
        self.assertTrue(Producto.objects.filter(pk=self.as_.pk).exists())

    def test_la_lista_y_el_formulario_muestran_los_componentes(self):
        self.client.force_login(self.admin)
        lista = self.client.get(reverse("productos")).content.decode()
        self.assertIn("2 × Completo", lista)
        self.assertIn("Combo", lista)
        form = self.client.get(reverse("producto_editar", args=[self.combo.pk])).content.decode()
        for esperado in ("Componentes del combo", "componentes-TOTAL_FORMS", "Productos que se pueden elegir", "mas-componentes"):
            self.assertIn(esperado, form)


class CasillasDeOpcionesTests(CombosBase):
    """La lista «Productos que se pueden elegir»: cada casilla debe estar emparejada con SU nombre y dibujarse a su lado
    (antes se apilaba encima del nombre y parecía que cada casilla pertenecía al producto de arriba)."""

    def _html(self, url):
        self.client.force_login(self.admin)
        return self.client.get(url).content.decode()

    def test_cada_casilla_esta_dentro_de_la_etiqueta_de_su_producto(self):
        import re
        html = self._html(reverse("producto_editar", args=[self.combo.pk]))
        bloque = re.search(r'<div id="id_componentes-0-opciones">(.*?)</div>\s*</div>\s*(?:<label|</div>)', html, re.S).group(1)
        pares = re.findall(r'<label for="(?P<para>[^"]+)"><input type="checkbox" name="componentes-0-opciones" value="(?P<valor>\d+)" '
                           r'id="(?P<id>[^"]+)"(?P<marcada> checked)?>\s*(?P<nombre>[^<]+?)</label>', bloque)
        self.assertEqual(len(pares), Producto.objects.exclude(pk=self.combo.pk).count())
        for para, valor, id_, marcada, nombre in pares:
            self.assertEqual(para, id_)                                                      # la etiqueta apunta a su propia casilla
            self.assertEqual(Producto.objects.get(pk=int(valor)).nombre, nombre.strip())     # y el valor es el de ese producto
            self.assertEqual(bool(marcada), nombre.strip() in ("Completo", "Completo as"))   # marcada = es opción del combo

    def test_el_css_pone_la_casilla_al_lado_del_nombre_y_alcanza_a_las_filas_nuevas(self):
        from pathlib import Path
        css = (Path(__file__).parent / "static" / "sistema" / "app.css").read_text()
        self.assertIn('.componente [id$="-opciones"] label{display:flex;align-items:center', css)
        self.assertNotIn(".componente ul label", css)            # Django 5 dibuja <div>, no <ul>: esa regla nunca se aplicaba
        for url in (reverse("producto_crear"), reverse("producto_editar", args=[self.combo.pk])):
            html = self._html(url)
            self.assertIn('id="id_componentes-0-opciones"', html)            # fila real
            self.assertIn('id="id_componentes-__prefix__-opciones"', html)   # plantilla de «+ Agregar componente»
