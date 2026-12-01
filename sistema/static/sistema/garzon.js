(() => {
  const productos = JSON.parse(document.getElementById("datos-productos").textContent);
  const agregados = JSON.parse(document.getElementById("datos-agregados").textContent);
  const insumos = JSON.parse(document.getElementById("datos-insumos").textContent);
  const $ = (id) => document.getElementById(id);
  const clp = (n) => "$" + Math.round(n).toLocaleString("es-CL");
  const lineas = [];         // {id, producto, cantidad, sin:Set, ags:Map, slots:[...]|null, slotAbierto}
  const sueltos = new Map(); // agregados sueltos de todo el pedido: id -> cantidad
  let abierta = null;        // línea con el editor «Personalizar» abierto
  let foco = null;           // control a re-enfocar después de redibujar
  let siguiente = 1;
  let inicio = null;         // para medir el objetivo de RNF01 (menos de 30 s)

  const canalActual = () => (document.querySelector('input[name="canal"]:checked') || {}).value || null;
  const csrf = () => (document.cookie.match(/csrftoken=([^;]+)/) || [])[1];
  const tocar = () => { if (!inicio) inicio = Date.now(); };
  const prod = (id) => productos.find((x) => x.id === id);
  const agr = (id) => agregados.find((x) => x.id === id);
  const el = (tag, clase, texto) => { const e = document.createElement(tag); if (clase) e.className = clase; if (texto !== undefined) e.textContent = texto; return e; };

  // ---- datos de una línea. Un combo (por ejemplo «Combo 2») trae «slots»: un componente por cada completo,
  //      cada uno con su producto, sus ingredientes quitados y sus agregados, independientes de los demás.
  const conAgregados = (x) => [...x.ags].filter(([, c]) => c > 0);
  const extrasInsumo = (x) => x.insumosExtra || [];
  const firmaInsumos = (x) => extrasInsumo(x).slice().sort((a, b) => Number(a.insumo) - Number(b.insumo))
    .map((extra) => `${extra.insumo}x${Number(String(extra.cantidad).replace(",", "."))}`).join(",");
  const cantidadExtraValida = (valor) => {
    const texto = String(valor).trim();
    const cantidad = Number(texto.replace(",", "."));
    return /^\d{1,6}([.,]\d{1,2})?$/.test(texto) && cantidad > 0 && cantidad <= 99;
  };
  const claveSlot = (s) => `${s.grupo}.${s.posicion}`;
  const grupoDe = (l, s) => prod(l.producto).componentes.find((g) => g.id === s.grupo);
  const opcionDe = (l, s) => grupoDe(l, s).opciones.find((o) => o.id === s.producto);
  const slotSinCambios = (l, s) => s.sin.size === 0 && extrasInsumo(s).length === 0
    && conAgregados(s).length === 0 && s.producto === grupoDe(l, s).opciones[0].id;
  const sinCambios = (l) => l.sin.size === 0 && conAgregados(l).length === 0 && (!l.slots || l.slots.every((s) => slotSinCambios(l, s)));
  const firmaSin = (x) => [...x.sin].sort((a, b) => a - b).join(",");
  const firmaAg = (x) => conAgregados(x).sort((a, b) => a[0] - b[0]).map(([a, c]) => `${a}x${c}`).join(",");
  const firma = (l) => [l.producto, firmaSin(l), firmaAg(l), (l.slots || []).map((s) =>
    `${claveSlot(s)}:${s.producto}:${firmaSin(s)}:${firmaInsumos(s)}:${firmaAg(s)}`).join(";")].join("|");
  const precioAg = (x) => conAgregados(x).reduce((t, [a, c]) => t + agr(a).precio * c, 0);
  const precioUnidad = (l) => prod(l.producto).precio + precioAg(l) + (l.slots || []).reduce((t, s) => t + precioAg(s), 0);
  const sePuedePedir = (p) => (p.componentes || []).every((g) => g.opciones.length > 0);

  function slotsPorDefecto(p) {
    const slots = [];
    (p.componentes || []).forEach((g) => {
      for (let n = 1; n <= g.cantidad; n++) slots.push({
        grupo: g.id, posicion: n, producto: g.opciones[0].id, sin: new Set(), insumosExtra: [], ags: new Map(),
      });
    });
    return slots.length ? slots : null;
  }
  const nuevaLinea = (pid) => ({ id: siguiente++, producto: pid, cantidad: 1, sin: new Set(), ags: new Map(), slots: slotsPorDefecto(prod(pid)), slotAbierto: null });
  const clonar = (l) => ({ id: siguiente++, producto: l.producto, cantidad: 1, sin: new Set(l.sin), ags: new Map(l.ags),
    slots: l.slots ? l.slots.map((s) => ({
      ...s, sin: new Set(s.sin), insumosExtra: extrasInsumo(s).map((extra) => ({ ...extra })), ags: new Map(s.ags),
    })) : null, slotAbierto: null });

  // Une líneas idénticas (mismo producto, mismos componentes, mismos ingredientes quitados y mismos agregados).
  function fusionar() {
    for (let i = 0; i < lineas.length; i++) {
      for (let j = lineas.length - 1; j > i; j--) {
        if (firma(lineas[i]) === firma(lineas[j])) { lineas[i].cantidad = Math.min(99, lineas[i].cantidad + lineas[j].cantidad); lineas.splice(j, 1); }
      }
    }
  }

  function agregarProducto(id) {
    tocar();
    const igual = lineas.find((l) => l.producto === id && sinCambios(l) && l.id !== abierta);
    if (igual) igual.cantidad = Math.min(99, igual.cantidad + 1);
    else lineas.push(nuevaLinea(id));
    pintar();
  }

  function dibujarOpciones(elemento, opciones, alTocar) {
    const grilla = $(elemento);
    opciones.forEach((opcion) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "btn producto";
      b.append(el("span", "", opcion.nombre), el("small", "", opcion.componentes && opcion.componentes.length ? `${clp(opcion.precio)} · combo` : clp(opcion.precio)));
      if (opcion.componentes && !sePuedePedir(opcion)) { b.disabled = true; b.title = "Este combo no tiene productos disponibles. Avisa al administrador."; }
      b.addEventListener("click", () => alTocar(opcion.id));
      grilla.append(b);
    });
  }
  dibujarOpciones("productos", productos, agregarProducto);
  dibujarOpciones("agregados", agregados, (id) => { tocar(); sueltos.set(id, Math.min(99, (sueltos.get(id) || 0) + 1)); pintar(); });

  // ---- personalizar una línea: quitar ingredientes y sumar agregados SOLO a ese producto (o a cada componente del combo) ----
  function personalizar(l) {
    if (abierta === l.id) { abierta = null; fusionar(); pintar(); return; }
    abierta = null; fusionar();
    if (!lineas.includes(l)) { pintar(); return; }
    let objetivo = l;
    if (l.cantidad > 1) {   // se separa 1 unidad para personalizar solo esa (las demás siguen iguales)
      l.cantidad -= 1;
      objetivo = clonar(l);
      lineas.splice(lineas.indexOf(l) + 1, 0, objetivo);
    }
    abierta = objetivo.id;
    objetivo.slotAbierto = objetivo.slots ? claveSlot(objetivo.slots[0]) : null;
    pintar();
  }

  // Controles reutilizables: casillas «Sin …» y contadores de agregados, para una línea o para un componente.
  function controlesQuitar(padre, ingredientes, x, pref) {
    if (!ingredientes.length) { padre.append(el("p", "ayuda", "Este producto no tiene ingredientes en su receta: no hay nada que quitar.")); return; }
    padre.append(el("p", "ayuda", "Lo que quites no se descuenta del inventario en este pedido."));
    ingredientes.forEach((ing) => {
      const lab = el("label", "check"), cb = document.createElement("input");
      cb.type = "checkbox"; cb.checked = x.sin.has(ing.id); cb.dataset.foco = `${pref}sin${ing.id}`;
      cb.addEventListener("change", () => { cb.checked ? x.sin.add(ing.id) : x.sin.delete(ing.id); foco = cb.dataset.foco; pintar(); });
      lab.append(cb, document.createTextNode(` Sin ${ing.nombre}`)); padre.append(lab);
    });
  }
  function controlesAgregados(padre, x, pref) {
    agregados.forEach((a) => {
      const fila = el("div", "fila-agregado"), n = x.ags.get(a.id) || 0;
      fila.append(el("span", "", `${a.nombre} (${clp(a.precio)})`));
      const ctl = el("span", "ctl");
      const menos = btn("−", `Quitar ${a.nombre}`, () => { const v = (x.ags.get(a.id) || 0) - 1; v > 0 ? x.ags.set(a.id, v) : x.ags.delete(a.id); foco = `${pref}ag${a.id}m`; pintar(); });
      menos.dataset.foco = `${pref}ag${a.id}m`; menos.disabled = n === 0;
      const mas = btn("+", `Agregar ${a.nombre}`, () => { x.ags.set(a.id, Math.min(20, (x.ags.get(a.id) || 0) + 1)); foco = `${pref}ag${a.id}p`; pintar(); });
      mas.dataset.foco = `${pref}ag${a.id}p`; mas.disabled = n >= 20;
      ctl.append(menos, el("b", "", String(n)), mas); fila.append(ctl); padre.append(fila);
    });
  }

  function controlesInsumosExtra(padre, x, pref) {
    if (!insumos.length) {
      padre.append(el("p", "ayuda", "No hay insumos en el inventario para sumar."));
      return;
    }
    extrasInsumo(x).forEach((extra, indice) => {
      const fila = el("div", "fila-agregado");
      const selector = document.createElement("select");
      selector.setAttribute("aria-label", "Insumo extra del componente");
      selector.dataset.foco = `${pref}insumo${indice}`;
      const vacio = document.createElement("option");
      vacio.value = ""; vacio.textContent = "Elige un insumo";
      selector.append(vacio);
      const usados = new Set(extrasInsumo(x)
        .filter((_, otro) => otro !== indice)
        .map((item) => Number(item.insumo)));
      insumos.forEach((insumo) => {
        if (usados.has(insumo.id)) return;
        const opcion = document.createElement("option");
        opcion.value = insumo.id; opcion.textContent = `${insumo.nombre} (${insumo.unidad})`;
        opcion.selected = Number(extra.insumo) === insumo.id;
        selector.append(opcion);
      });
      selector.addEventListener("change", () => {
        extra.insumo = Number(selector.value) || "";
        foco = selector.dataset.foco;
        pintar();
      });

      const cantidad = document.createElement("input");
      cantidad.type = "text"; cantidad.inputMode = "decimal"; cantidad.maxLength = 9;
      cantidad.placeholder = "Cantidad"; cantidad.value = extra.cantidad;
      cantidad.setAttribute("aria-label", "Cantidad del insumo extra");
      cantidad.dataset.foco = `${pref}cantidad${indice}`;
      cantidad.addEventListener("input", () => { extra.cantidad = cantidad.value; validar(); });
      cantidad.addEventListener("change", () => { foco = cantidad.dataset.foco; pintar(); });

      const quitar = btn("−", "Quitar insumo extra", () => {
        x.insumosExtra.splice(indice, 1); pintar();
      });
      fila.append(selector, cantidad, quitar);
      padre.append(fila);
    });
    const agregar = btn("+ Insumo", "Agregar insumo extra", () => {
      x.insumosExtra.push({ insumo: "", cantidad: "1" });
      pintar();
    });
    agregar.disabled = extrasInsumo(x).length >= insumos.length;
    padre.append(agregar);
  }

  const nombresSin = (ings, x) => [...x.sin].map((id) => ings.find((i) => i.id === id)?.nombre).filter(Boolean);
  function modsTexto(ings, x) {
    const partes = [];
    if (x.sin.size) partes.push("Sin " + nombresSin(ings, x).join(", "));
    conAgregados(x).forEach(([a, c]) => partes.push(`+ ${agr(a).nombre}${c > 1 ? ` ×${c}` : ""}`));
    return partes.join(" · ");
  }
  const resumenSlot = (l, s) => {
    const o = opcionDe(l, s);
    const extras = extrasInsumo(s).map((extra) => {
      const insumo = insumos.find((item) => item.id === Number(extra.insumo));
      return insumo ? `+ ${insumo.nombre} ${extra.cantidad} ${insumo.unidad}` : "";
    }).filter(Boolean);
    const cambios = [modsTexto(o.ingredientes, s), ...extras].filter(Boolean).join(" · ");
    return cambios ? `${o.nombre} · ${cambios}` : o.nombre;
  };

  // Un componente del combo («Completo 2 de 2»): se edita por separado de los demás.
  function tarjetaSlot(l, s) {
    const g = grupoDe(l, s), o = opcionDe(l, s), clave = claveSlot(s), abierto = l.slotAbierto === clave;
    const t = el("div", "slot" + (abierto ? " abierto" : ""));
    const cab = el("div", "slot-cab");
    cab.append(el("strong", "", `${g.nombre} ${s.posicion} de ${g.cantidad}`), el("span", "slot-res" + (slotSinCambios(l, s) ? "" : " cambiado"), resumenSlot(l, s)));
    const b = el("button", "btn chico", abierto ? "Cerrar" : "Editar");
    b.type = "button"; b.setAttribute("aria-expanded", String(abierto)); b.dataset.foco = `slot${clave}`;
    b.setAttribute("aria-label", `${abierto ? "Cerrar" : "Editar"} ${g.nombre} ${s.posicion} de ${g.cantidad}`);
    b.addEventListener("click", () => { l.slotAbierto = abierto ? null : clave; foco = `slot${clave}`; pintar(); });
    cab.append(b); t.append(cab);
    if (abierto) {
      const cuerpo = el("div", "slot-cuerpo");
      if (g.opciones.length > 1) {
        const lab = el("label", "", `${g.nombre} ${s.posicion}: producto`), sel = document.createElement("select");
        sel.dataset.foco = `prod${clave}`;
        g.opciones.forEach((op) => { const opt = document.createElement("option"); opt.value = op.id; opt.textContent = op.nombre; if (op.id === s.producto) opt.selected = true; sel.append(opt); });
        sel.addEventListener("change", () => { s.producto = Number(sel.value); s.sin.clear(); foco = sel.dataset.foco; pintar(); });   // otro producto = otros ingredientes
        lab.append(sel); cuerpo.append(lab);
      }
      const q = el("fieldset", "grupo"); q.append(el("legend", "", "Quitar ingredientes")); controlesQuitar(q, o.ingredientes, s, `s${clave}`); cuerpo.append(q);
      const extraInsumos = el("fieldset", "grupo");
      extraInsumos.append(el("legend", "", `Insumos extra para ${g.nombre} ${s.posicion}`));
      controlesInsumosExtra(extraInsumos, s, `s${clave}`);
      cuerpo.append(extraInsumos);
      if (agregados.length) { const a = el("fieldset", "grupo"); a.append(el("legend", "", `Agregados para ${g.nombre} ${s.posicion}`)); controlesAgregados(a, s, `s${clave}`); cuerpo.append(a); }
      t.append(cuerpo);
    }
    return t;
  }

  function editor(l) {
    const p = prod(l.producto), caja = el("div", "editor");
    if (l.slots) {
      caja.append(el("p", "ayuda", "Cada componente se edita por separado: elige el producto, quita ingredientes, suma insumos del inventario o agrega extras solo a ese."));
      l.slots.forEach((s) => caja.append(tarjetaSlot(l, s)));
    }
    if (!l.slots || p.ingredientes.length) {
      const quitar = el("fieldset", "grupo");
      quitar.append(el("legend", "", l.slots ? "Quitar del combo (no de un componente)" : "Quitar ingredientes"));
      controlesQuitar(quitar, p.ingredientes, l, "l"); caja.append(quitar);
    }
    if (agregados.length) {
      const sumar = el("fieldset", "grupo");
      sumar.append(el("legend", "", l.slots ? "Agregados para todo el combo" : "Agregados para este producto"));
      controlesAgregados(sumar, l, "l"); caja.append(sumar);
    }
    const listo = el("button", "btn chico primario", "Listo"); listo.type = "button";
    listo.addEventListener("click", () => { abierta = null; fusionar(); pintar(); });
    caja.append(listo);
    return caja;
  }

  // ---- comanda ----
  function resumen(l) {   // líneas de texto que se ven bajo el producto
    const salida = [], propio = modsTexto(prod(l.producto).ingredientes, l);
    if (propio) salida.push({ texto: propio, cambiado: true });
    (l.slots || []).forEach((s) => salida.push({ texto: `${grupoDe(l, s).nombre} ${s.posicion}: ${resumenSlot(l, s)}`, cambiado: !slotSinCambios(l, s) }));
    return salida;
  }
  function pintar() {
    const ul = $("lineas"); ul.replaceChildren();
    let total = 0;
    if (!lineas.length && !sueltos.size) ul.append(el("li", "suave", "Aún no hay productos."));
    lineas.forEach((l) => {
      const nombre = prod(l.producto).nombre, subtotal = precioUnidad(l) * l.cantidad;
      total += subtotal;
      const li = el("li", "linea"), fila = el("div", "fila-linea");
      const ctl = el("span", "ctl");
      ctl.append(
        btn("−", `Quitar uno de ${nombre}`, () => { l.cantidad > 1 ? (l.cantidad -= 1) : lineas.splice(lineas.indexOf(l), 1); if (abierta === l.id && !lineas.includes(l)) abierta = null; pintar(); }),
        el("b", "", String(l.cantidad)),
        Object.assign(btn("+", `Agregar uno de ${nombre}`, () => { l.cantidad = Math.min(99, l.cantidad + 1); pintar(); }), { disabled: l.cantidad >= 99 }));
      fila.append(el("span", "", nombre), ctl, el("span", "num", clp(subtotal)));
      li.append(fila);
      resumen(l).forEach((r) => li.append(el("div", "mods" + (r.cambiado ? "" : " neutro"), r.texto)));
      const p = el("button", "btn chico", abierta === l.id ? "Cerrar" : "Personalizar");
      p.type = "button"; p.setAttribute("aria-expanded", String(abierta === l.id));
      p.setAttribute("aria-label", `${abierta === l.id ? "Cerrar" : "Personalizar"} ${nombre}: quitar ingredientes o sumar agregados`);
      p.addEventListener("click", () => personalizar(l));
      li.append(p);
      if (abierta === l.id) li.append(editor(l));
      ul.append(li);
    });
    sueltos.forEach((cant, id) => {
      const a = agr(id), nombre = `+ ${a.nombre} (suelto)`;
      total += a.precio * cant;
      const li = el("li", "linea"), fila = el("div", "fila-linea"), ctl = el("span", "ctl");
      ctl.append(
        btn("−", `Quitar uno de ${nombre}`, () => { cant > 1 ? sueltos.set(id, cant - 1) : sueltos.delete(id); pintar(); }),
        el("b", "", String(cant)),
        Object.assign(btn("+", `Agregar uno de ${nombre}`, () => { sueltos.set(id, Math.min(99, cant + 1)); pintar(); }), { disabled: cant >= 99 }));
      fila.append(el("span", "", nombre), ctl, el("span", "num", clp(a.precio * cant)));
      li.append(fila); ul.append(li);
    });
    if (canalActual() === "domicilio") total += Number($("f-denvio").value) || 0;
    $("total").textContent = clp(total);
    validar();
    if (foco) { const c = ul.querySelector(`[data-foco="${foco}"]`); if (c && !c.disabled) c.focus(); foco = null; }
  }
  function btn(txt, aria, fn) {
    const b = document.createElement("button"); b.type = "button"; b.className = "btn mini"; b.textContent = txt;
    b.setAttribute("aria-label", aria); b.addEventListener("click", fn); return b;
  }

  // ---- canal y datos ----
  document.querySelectorAll('input[name="canal"]').forEach((r) => r.addEventListener("change", () => {
    tocar();
    $("datos-canal").hidden = false;
    document.querySelectorAll("[data-canal]").forEach((d) => (d.hidden = d.dataset.canal !== canalActual()));
    pintar();
  }));
  document.querySelectorAll(".datos input, #f-obs").forEach((i) => i.addEventListener("input", pintar));

  function faltante() {
    const c = canalActual();
    if (!c) return "Elige el canal de venta.";
    if (!lineas.length) return "Agrega al menos un producto.";
    for (const linea of lineas) {
      for (const componente of linea.slots || []) {
        for (const extra of extrasInsumo(componente)) {
          if (!extra.insumo || !cantidadExtraValida(extra.cantidad))
            return "Completa o quita cada fila de insumo extra.";
          if (componente.sin.has(Number(extra.insumo)))
            return "No puedes sumar como extra un ingrediente marcado para quitar.";
        }
      }
    }
    if (c === "retiro" && !$("f-retiro").value.trim()) return "Indica el nombre de quien retira.";
    if (c === "domicilio" && !($("f-dnombre").value.trim() && $("f-dtel").value.trim() && $("f-ddir").value.trim()))
      return "Completa nombre, teléfono y dirección.";
    return "";
  }
  function validar() {
    const f = faltante();
    $("enviar").disabled = !!f;
    $("motivo").textContent = f || "Listo para enviar.";
  }

  // ---- enviar ----
  $("enviar").addEventListener("click", async () => {
    const c = canalActual(); const err = $("error"); err.hidden = true;
    const datos = c === "retiro" ? { nombre: $("f-retiro").value }
      : { nombre: $("f-dnombre").value, telefono: $("f-dtel").value, direccion: $("f-ddir").value, envio: $("f-denvio").value };
    $("enviar").disabled = true;
    try {
      fusionar(); abierta = null;
      const r = await fetch("/api/pedidos/", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
        body: JSON.stringify({
          canal: c, datos, observaciones: $("f-obs").value,
          items: lineas.map((l) => ({ producto: l.producto, cantidad: l.cantidad, sin: [...l.sin],
            agregados: conAgregados(l).map(([agregado, cantidad]) => ({ agregado, cantidad })),
            ...(l.slots ? { componentes: l.slots.map((s) => ({ grupo: s.grupo, posicion: s.posicion, producto: s.producto, sin: [...s.sin],
              insumos_extra: extrasInsumo(s).map(({ insumo, cantidad }) => ({ insumo, cantidad })),
              agregados: conAgregados(s).map(([agregado, cantidad]) => ({ agregado, cantidad })) })) } : {}) })),
          agregados: [...sueltos].map(([agregado, cantidad]) => ({ agregado, cantidad })),
        }) });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || "No se pudo enviar el pedido.");
      const seg = Math.round((Date.now() - inicio) / 1000);
      $("cronometro").textContent = `Pedido #${d.id} enviado a cocina en ${seg} s` + (seg <= 30 ? "." : " (la meta es 30 s).");
      lineas.length = 0; sueltos.clear(); abierta = null; inicio = null;
      document.querySelectorAll('input[name="canal"]').forEach((x) => (x.checked = false));
      document.querySelectorAll(".datos input, #f-obs").forEach((i) => (i.value = i.id === "f-denvio" ? "0" : ""));
      $("datos-canal").hidden = true; pintar();
    } catch (e) { err.textContent = e.message; err.hidden = false; validar(); }
  });

  // ---- pedidos listos para entregar (aviso al garzón) ----
  async function listos() {
    try {
      const d = await (await fetch("/api/pedidos/listos/")).json();
      const cont = $("listos"); cont.replaceChildren(); cont.hidden = !d.listos.length;
      d.listos.forEach((p) => {
        const s = document.createElement("span"); s.textContent = `Pedido #${p.id} listo · ${p.canal} ${p.ref}`;
        const b = btn("Entregado", `Marcar entregado el pedido ${p.id}`, async () => {
          await fetch(`/api/pedidos/${p.id}/entregar/`, { method: "POST", headers: { "X-CSRFToken": csrf() } }); listos();
        });
        b.className = "btn chico claro"; cont.append(s, b);
      });
    } catch (_) { /* reintenta en el próximo ciclo */ }
  }
  listos(); setInterval(listos, 3000);
  pintar();
})();
