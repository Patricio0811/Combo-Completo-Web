(() => {
  const productos = JSON.parse(document.getElementById("datos-productos").textContent);
  const agregados = JSON.parse(document.getElementById("datos-agregados").textContent);
  const $ = (id) => document.getElementById(id);
  const clp = (n) => "$" + Math.round(n).toLocaleString("es-CL");
  const lineas = [];         // {id, producto, cantidad, sin:Set<insumo>, ags:Map<agregado, cantidad por unidad>}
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
  const conAgregados = (l) => [...l.ags].filter(([, c]) => c > 0);
  const sinCambios = (l) => l.sin.size === 0 && conAgregados(l).length === 0;
  const firma = (l) => [l.producto, [...l.sin].sort((a, b) => a - b).join(","), conAgregados(l).sort((a, b) => a[0] - b[0]).map(([a, c]) => `${a}x${c}`).join(",")].join("|");
  const precioUnidad = (l) => prod(l.producto).precio + conAgregados(l).reduce((s, [a, c]) => s + agr(a).precio * c, 0);

  // Une líneas idénticas (mismo producto, mismos ingredientes quitados y mismos agregados).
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
    else lineas.push({ id: siguiente++, producto: id, cantidad: 1, sin: new Set(), ags: new Map() });
    pintar();
  }

  function dibujarOpciones(elemento, opciones, alTocar) {
    const grilla = $(elemento);
    opciones.forEach((opcion) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "btn producto";
      b.append(el("span", "", opcion.nombre), el("small", "", clp(opcion.precio)));
      b.addEventListener("click", () => alTocar(opcion.id));
      grilla.append(b);
    });
  }
  dibujarOpciones("productos", productos, agregarProducto);
  dibujarOpciones("agregados", agregados, (id) => { tocar(); sueltos.set(id, Math.min(99, (sueltos.get(id) || 0) + 1)); pintar(); });

  // ---- personalizar una línea: quitar ingredientes y sumar agregados SOLO a ese producto ----
  function personalizar(l) {
    if (abierta === l.id) { abierta = null; fusionar(); pintar(); return; }
    abierta = null; fusionar();
    if (!lineas.includes(l)) { pintar(); return; }
    if (l.cantidad > 1) {   // se separa 1 unidad para personalizar solo esa (los demás siguen iguales)
      l.cantidad -= 1;
      const nueva = { id: siguiente++, producto: l.producto, cantidad: 1, sin: new Set(), ags: new Map() };
      lineas.splice(lineas.indexOf(l) + 1, 0, nueva); abierta = nueva.id;
    } else abierta = l.id;
    pintar();
  }

  function editor(l) {
    const p = prod(l.producto);
    const caja = el("div", "editor");
    const quitar = el("fieldset", "grupo");
    quitar.append(el("legend", "", "Quitar ingredientes"));
    if (p.ingredientes.length) {
      quitar.append(el("p", "ayuda", "Lo que quites no se descuenta del inventario en este pedido."));
      p.ingredientes.forEach((ing) => {
        const lab = el("label", "check"), cb = document.createElement("input");
        cb.type = "checkbox"; cb.checked = l.sin.has(ing.id); cb.dataset.foco = `sin${ing.id}`;
        cb.addEventListener("change", () => { cb.checked ? l.sin.add(ing.id) : l.sin.delete(ing.id); foco = cb.dataset.foco; pintar(); });
        lab.append(cb, document.createTextNode(` Sin ${ing.nombre}`)); quitar.append(lab);
      });
    } else quitar.append(el("p", "ayuda", "Este producto no tiene ingredientes en su receta: no hay nada que quitar."));
    caja.append(quitar);
    if (agregados.length) {
      const sumar = el("fieldset", "grupo");
      sumar.append(el("legend", "", "Agregados para este producto"));
      agregados.forEach((a) => {
        const fila = el("div", "fila-agregado"), n = l.ags.get(a.id) || 0;
        fila.append(el("span", "", `${a.nombre} (${clp(a.precio)})`));
        const ctl = el("span", "ctl");
        const menos = btn("−", `Quitar ${a.nombre}`, () => { const v = (l.ags.get(a.id) || 0) - 1; v > 0 ? l.ags.set(a.id, v) : l.ags.delete(a.id); foco = `ag${a.id}m`; pintar(); });
        menos.dataset.foco = `ag${a.id}m`; menos.disabled = n === 0;
        const mas = btn("+", `Agregar ${a.nombre}`, () => { l.ags.set(a.id, Math.min(20, (l.ags.get(a.id) || 0) + 1)); foco = `ag${a.id}p`; pintar(); });
        mas.dataset.foco = `ag${a.id}p`; mas.disabled = n >= 20;
        ctl.append(menos, el("b", "", String(n)), mas); fila.append(ctl); sumar.append(fila);
      });
      caja.append(sumar);
    }
    const listo = el("button", "btn chico primario", "Listo"); listo.type = "button";
    listo.addEventListener("click", () => { abierta = null; fusionar(); pintar(); });
    caja.append(listo);
    return caja;
  }

  // ---- comanda ----
  function resumen(l) {
    const partes = [];
    if (l.sin.size) partes.push("Sin " + [...l.sin].map((id) => prod(l.producto).ingredientes.find((i) => i.id === id)?.nombre).filter(Boolean).join(", "));
    conAgregados(l).forEach(([a, c]) => partes.push(`+ ${agr(a).nombre}${c > 1 ? ` ×${c}` : ""}`));
    return partes.join(" · ");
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
      const r = resumen(l);
      if (r) li.append(el("div", "mods", r));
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
            agregados: conAgregados(l).map(([agregado, cantidad]) => ({ agregado, cantidad })) })),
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
