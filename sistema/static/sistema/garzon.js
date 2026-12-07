(() => {
  const productos = JSON.parse(document.getElementById("datos-productos").textContent);
  const agregados = JSON.parse(document.getElementById("datos-agregados").textContent);
  const $ = (id) => document.getElementById(id);
  const edicion = $("edicion");   // caja: se suman productos a un pedido que ya existe (no hay canal ni datos)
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
  const claveSlot = (s) => `${s.grupo}.${s.posicion}`;
  const grupoDe = (l, s) => prod(l.producto).componentes.find((g) => g.id === s.grupo);
  const claveOpcion = (o) => `${o.tipo}:${o.id}`;   // «p:12» = producto registrado · «o:3» = producto personalizado del combo
  const opcionDe = (l, s) => grupoDe(l, s).opciones.find((o) => claveOpcion(o) === s.eleccion);
  const slotSinCambios = (l, s) => s.sin.size === 0 && conAgregados(s).length === 0 && s.eleccion === claveOpcion(grupoDe(l, s).opciones[0]);
  const sinCambios = (l) => l.sin.size === 0 && conAgregados(l).length === 0 && (!l.slots || l.slots.every((s) => slotSinCambios(l, s)));
  const firmaSin = (x) => [...x.sin].sort((a, b) => a - b).join(",");
  const firmaAg = (x) => conAgregados(x).sort((a, b) => a[0] - b[0]).map(([a, c]) => `${a}x${c}`).join(",");
  const firma = (l) => [l.producto, firmaSin(l), firmaAg(l), (l.slots || []).map((s) => `${claveSlot(s)}:${s.eleccion}:${firmaSin(s)}:${firmaAg(s)}`).join(";")].join("|");
  const precioAg = (x) => conAgregados(x).reduce((t, [a, c]) => t + agr(a).precio * c, 0);
  const precioUnidad = (l) => prod(l.producto).precio + precioAg(l) + (l.slots || []).reduce((t, s) => t + precioAg(s), 0);
  const sePuedePedir = (p) => (p.componentes || []).every((g) => g.opciones.length > 0);

  function slotsPorDefecto(p) {
    const slots = [];
    (p.componentes || []).forEach((g) => {
      for (let n = 1; n <= g.cantidad; n++) slots.push({ grupo: g.id, posicion: n, eleccion: claveOpcion(g.opciones[0]), sin: new Set(), ags: new Map() });
    });
    return slots.length ? slots : null;
  }
  const nuevaLinea = (pid) => ({ id: siguiente++, producto: pid, cantidad: 1, sin: new Set(), ags: new Map(), slots: slotsPorDefecto(prod(pid)), slotAbierto: null });
  const clonar = (l) => ({ id: siguiente++, producto: l.producto, cantidad: 1, sin: new Set(l.sin), ags: new Map(l.ags),
    slots: l.slots ? l.slots.map((s) => ({ ...s, sin: new Set(s.sin), ags: new Map(s.ags) })) : null, slotAbierto: null });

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

  function botonOpcion(opcion, alTocar) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn producto";
    b.append(el("span", "", opcion.nombre), el("small", "", opcion.componentes && opcion.componentes.length ? `${clp(opcion.precio)} · combo` : clp(opcion.precio)));
    if (opcion.componentes && !sePuedePedir(opcion)) { b.disabled = true; b.title = "Este combo no tiene productos disponibles. Avisa al administrador."; }
    b.addEventListener("click", () => alTocar(opcion.id));
    return b;
  }
  function dibujarOpciones(elemento, opciones, alTocar) {   // agregados: una sola grilla
    const grilla = $(elemento);
    opciones.forEach((opcion) => grilla.append(botonOpcion(opcion, alTocar)));
  }

  // Productos agrupados por categoría (Completos, Combos, Pichangas…), en el orden que manda el servidor.
  // Con 2 o más categorías aparecen botones para ver solo una; si ningún producto tiene categoría, se ve una sola grilla.
  function dibujarProductos(alTocar) {
    const cont = $("productos"), chips = $("filtro-categorias");
    cont.replaceChildren(); chips.replaceChildren();
    const grupos = new Map();
    productos.forEach((p) => { const k = p.categoria || ""; if (!grupos.has(k)) grupos.set(k, []); grupos.get(k).push(p); });
    const conNombre = [...grupos.keys()].some((k) => k);
    const secciones = [];
    grupos.forEach((lista, nombre) => {
      const sec = el("section", "categoria"); sec.dataset.categoria = nombre;
      if (conNombre) sec.append(el("h3", "", nombre || "Otros"));
      const grilla = el("div", "productos");
      lista.forEach((p) => grilla.append(botonOpcion(p, alTocar)));
      sec.append(grilla); cont.append(sec); secciones.push(sec);
    });
    if (conNombre && grupos.size > 1) {
      const botones = [];
      const mostrar = (cual) => {
        secciones.forEach((s) => { s.hidden = cual !== null && s.dataset.categoria !== cual; });
        botones.forEach(([b, k]) => b.setAttribute("aria-pressed", String(k === cual)));
      };
      [[null, "Todos"], ...[...grupos.keys()].map((k) => [k, k || "Otros"])].forEach(([clave, texto]) => {
        const b = el("button", "btn chico", texto); b.type = "button";
        b.addEventListener("click", () => mostrar(clave)); botones.push([b, clave]); chips.append(b);
      });
      chips.hidden = false; mostrar(null);
    }
  }
  dibujarProductos(agregarProducto);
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

  const nombresSin = (ings, x) => [...x.sin].map((id) => ings.find((i) => i.id === id)?.nombre).filter(Boolean);
  function modsTexto(ings, x) {
    const partes = [];
    if (x.sin.size) partes.push("Sin " + nombresSin(ings, x).join(", "));
    conAgregados(x).forEach(([a, c]) => partes.push(`+ ${agr(a).nombre}${c > 1 ? ` ×${c}` : ""}`));
    return partes.join(" · ");
  }
  const resumenSlot = (l, s) => { const o = opcionDe(l, s), m = modsTexto(o.ingredientes, s); return m ? `${o.nombre} · ${m}` : o.nombre; };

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
        g.opciones.forEach((op) => { const opt = document.createElement("option"); opt.value = claveOpcion(op); opt.textContent = op.nombre; if (claveOpcion(op) === s.eleccion) opt.selected = true; sel.append(opt); });
        sel.addEventListener("change", () => { s.eleccion = sel.value; s.sin.clear(); foco = sel.dataset.foco; pintar(); });   // otro producto = otros ingredientes
        lab.append(sel); cuerpo.append(lab);
      }
      const q = el("fieldset", "grupo"); q.append(el("legend", "", "Quitar ingredientes")); controlesQuitar(q, o.ingredientes, s, `s${clave}`); cuerpo.append(q);
      if (agregados.length) { const a = el("fieldset", "grupo"); a.append(el("legend", "", `Agregados para ${g.nombre} ${s.posicion}`)); controlesAgregados(a, s, `s${clave}`); cuerpo.append(a); }
      t.append(cuerpo);
    }
    return t;
  }

  function editor(l) {
    const p = prod(l.producto), caja = el("div", "editor");
    if (l.slots) {
      caja.append(el("p", "ayuda", "Cada componente se edita por separado: elige el producto, quita ingredientes o agrega extras solo a ese."));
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
    if (edicion) total += Number(edicion.dataset.total);
    if (canalActual() === "domicilio" && $("f-dsumar").checked) total += Number($("f-denvio").value) || 0;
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
    if (edicion) return lineas.length || sueltos.size ? "" : "Elige al menos un producto o agregado.";
    const c = canalActual();
    if (!c) return "Elige el canal de venta.";
    if (!lineas.length) return "Agrega al menos un producto.";
    if (c === "retiro" && !$("f-retiro").value.trim()) return "Indica el nombre de quien retira.";
    if (c === "domicilio" && !($("f-dnombre").value.trim() && $("f-dtel").value.trim() && $("f-ddir").value.trim()))
      return "Completa nombre, teléfono y dirección.";
    return "";
  }
  function validar() {
    const f = faltante();
    $("enviar").disabled = !!f;
    $("motivo").textContent = f || (edicion ? "Listo para agregar." : "Listo para enviar.");
  }

  // ---- enviar ----
  $("enviar").addEventListener("click", async () => {
    const c = canalActual(); const err = $("error"); err.hidden = true;
    const datos = edicion ? null : c === "retiro" ? { nombre: $("f-retiro").value }
      : { nombre: $("f-dnombre").value, telefono: $("f-dtel").value, direccion: $("f-ddir").value, envio: $("f-denvio").value, sumar_envio: $("f-dsumar").checked };
    $("enviar").disabled = true;
    try {
      fusionar(); abierta = null;
      const r = await fetch(edicion ? edicion.dataset.url : "/api/pedidos/", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
        body: JSON.stringify({
          ...(edicion ? {} : { canal: c, datos, observaciones: $("f-obs").value }),
          items: lineas.map((l) => ({ producto: l.producto, cantidad: l.cantidad, sin: [...l.sin],
            agregados: conAgregados(l).map(([agregado, cantidad]) => ({ agregado, cantidad })),
            ...(l.slots ? { componentes: l.slots.map((s) => ({ grupo: s.grupo, posicion: s.posicion, ...(s.eleccion.startsWith("p:") ? { producto: Number(s.eleccion.slice(2)) } : { opcion: Number(s.eleccion.slice(2)) }), sin: [...s.sin],
              agregados: conAgregados(s).map(([agregado, cantidad]) => ({ agregado, cantidad })) })) } : {}) })),
          agregados: [...sueltos].map(([agregado, cantidad]) => ({ agregado, cantidad })),
        }) });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || "No se pudo enviar el pedido.");
      if (edicion) { location.href = edicion.dataset.volver; return; }
      const seg = Math.round((Date.now() - inicio) / 1000);
      $("cronometro").textContent = `Pedido #${d.id} enviado a cocina en ${seg} s` + (seg <= 30 ? "." : " (la meta es 30 s).");
      lineas.length = 0; sueltos.clear(); abierta = null; inicio = null;
      document.querySelectorAll('input[name="canal"]').forEach((x) => (x.checked = false));
      document.querySelectorAll(".datos input, #f-obs").forEach((i) => { if (i.type === "checkbox") i.checked = true; else i.value = i.id === "f-denvio" ? "0" : ""; });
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
  if (!edicion) { listos(); setInterval(listos, 3000); }
  pintar();
})();
