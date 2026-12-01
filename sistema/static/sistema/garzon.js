(() => {
  const productos = JSON.parse(document.getElementById("datos-productos").textContent);
  const agregados = JSON.parse(document.getElementById("datos-agregados").textContent);
  const insumos = JSON.parse(document.getElementById("datos-insumos").textContent);
  const $ = (id) => document.getElementById(id);
  const clp = (n) => "$" + Math.round(n).toLocaleString("es-CL");
  const carrito = new Map();
  const configuraciones = new Map();
  const dialogo = $("combo-dialog");
  let inicio = null;

  const canalActual = () => (document.querySelector('input[name="canal"]:checked') || {}).value || null;
  const csrf = () => (document.cookie.match(/csrftoken=([^;]+)/) || [])[1];
  const tocar = () => { if (!inicio) inicio = Date.now(); };

  function btn(txt, aria, fn) {
    const b = document.createElement("button"); b.type = "button"; b.className = "btn mini"; b.textContent = txt;
    b.setAttribute("aria-label", aria); b.addEventListener("click", fn); return b;
  }

  function agregarProducto(opcion) {
    tocar();
    const key = `producto:${opcion.id}`;
    carrito.set(key, Math.min(99, (carrito.get(key) || 0) + 1));
    pintar();
  }

  function agregarAgregado(opcion) {
    tocar();
    const key = `agregado:${opcion.id}`;
    carrito.set(key, Math.min(99, (carrito.get(key) || 0) + 1));
    pintar();
  }

  function abrirConfiguracion(opcion, previa, guardar) {
    const estado = [];
    opcion.componentes.forEach((componente) => {
      for (let posicion = 0; posicion < componente.cantidad; posicion += 1) {
        const anterior = previa && previa[estado.length];
        estado.push(anterior ? JSON.parse(JSON.stringify(anterior)) : {
          componente: componente.id, producto: "", omitir: [], insumos_extra: [], agregados: [],
        });
      }
    });

    const contenido = $("combo-contenido");
    const error = $("combo-error");
    contenido.replaceChildren();
    error.hidden = true;

    function selector(catalogo, actual, onChange, textoVacio) {
      const select = document.createElement("select");
      select.setAttribute("aria-label", textoVacio);
      const vacio = document.createElement("option"); vacio.value = ""; vacio.textContent = textoVacio;
      select.append(vacio);
      catalogo.forEach((item) => {
        const op = document.createElement("option");
        op.value = item.id; op.textContent = item.unidad ? `${item.nombre} (${item.unidad})` : item.nombre;
        select.append(op);
      });
      select.value = actual || "";
      select.addEventListener("change", () => onChange(select.value));
      return select;
    }

    function editarInsumos(seleccion, contenedor) {
      contenedor.querySelectorAll(".combo-ingredientes, .combo-personalizacion").forEach((el) => el.remove());
      const receta = seleccion.opcion.receta;
      if (receta.length) {
        const bloque = document.createElement("fieldset"); bloque.className = "combo-ingredientes";
        const leyenda = document.createElement("legend"); leyenda.textContent = "Ingredientes incluidos";
        bloque.append(leyenda);
        receta.forEach((item) => {
          const label = document.createElement("label"); label.className = "combo-check";
          const check = document.createElement("input"); check.type = "checkbox"; check.checked = !seleccion.omitir.includes(item.id);
          check.addEventListener("change", () => {
            seleccion.omitir = check.checked
              ? seleccion.omitir.filter((id) => id !== item.id)
              : [...seleccion.omitir, item.id];
          });
          label.append(check, document.createTextNode(`${item.nombre} (${item.cantidad} ${item.unidad})`));
          bloque.append(label);
        });
        contenedor.append(bloque);
      }

      const extras = document.createElement("div"); extras.className = "combo-personalizacion";
      const extrasTitulo = document.createElement("strong"); extrasTitulo.textContent = "Agregar ingrediente";
      extras.append(extrasTitulo);
      const filasInsumos = document.createElement("div");
      seleccion.insumos_extra.forEach((extra, indice) => {
        const fila = document.createElement("div"); fila.className = "combo-extra-fila";
        fila.append(selector(insumos, extra.insumo, (valor) => { extra.insumo = Number(valor); }, "Elige un ingrediente"));
        const cantidad = document.createElement("input"); cantidad.type = "number"; cantidad.min = "0.01";
        cantidad.max = "99"; cantidad.step = "0.01"; cantidad.value = extra.cantidad;
        cantidad.setAttribute("aria-label", "Cantidad del ingrediente extra");
        cantidad.addEventListener("input", () => { extra.cantidad = cantidad.value; });
        fila.append(cantidad, btn("−", "Quitar ingrediente extra", () => {
          seleccion.insumos_extra.splice(indice, 1); editarInsumos(seleccion, contenedor);
        }));
        filasInsumos.append(fila);
      });
      extras.append(filasInsumos);
      extras.append(btn("+ Ingrediente", "Agregar ingrediente extra", () => {
        seleccion.insumos_extra.push({ insumo: "", cantidad: "1" }); editarInsumos(seleccion, contenedor);
      }));

      const agregadosTitulo = document.createElement("strong"); agregadosTitulo.textContent = "Agregar extra";
      extras.append(agregadosTitulo);
      const filasAgregados = document.createElement("div");
      seleccion.agregados.forEach((extra, indice) => {
        const fila = document.createElement("div"); fila.className = "combo-extra-fila";
        fila.append(selector(agregados, extra.agregado, (valor) => { extra.agregado = Number(valor); }, "Elige un agregado"));
        const cantidad = document.createElement("input"); cantidad.type = "number"; cantidad.min = "1";
        cantidad.max = "99"; cantidad.step = "1"; cantidad.value = extra.cantidad;
        cantidad.setAttribute("aria-label", "Cantidad del agregado extra");
        cantidad.addEventListener("input", () => { extra.cantidad = cantidad.value; });
        fila.append(cantidad, btn("−", "Quitar agregado extra", () => {
          seleccion.agregados.splice(indice, 1); editarInsumos(seleccion, contenedor);
        }));
        filasAgregados.append(fila);
      });
      extras.append(filasAgregados);
      extras.append(btn("+ Agregado", "Agregar agregado extra", () => {
        seleccion.agregados.push({ agregado: "", cantidad: 1 }); editarInsumos(seleccion, contenedor);
      }));
      contenedor.append(extras);
    }

    function dibujar() {
      contenido.replaceChildren();
      let indice = 0;
      opcion.componentes.forEach((componente) => {
        for (let posicion = 0; posicion < componente.cantidad; posicion += 1) {
          const seleccion = estado[indice];
          const bloque = document.createElement("fieldset"); bloque.className = "combo-unidad";
          const leyenda = document.createElement("legend");
          leyenda.textContent = `${componente.nombre} · unidad ${posicion + 1}`;
          bloque.append(leyenda);
          bloque.append(selector(componente.opciones, seleccion.producto, (valor) => {
            seleccion.producto = Number(valor) || "";
            const elegida = componente.opciones.find((item) => item.id === Number(valor));
            seleccion.opcion = elegida;
            seleccion.omitir = []; seleccion.insumos_extra = []; seleccion.agregados = [];
            dibujar();
          }, "Elige un producto"));
          seleccion.componente = componente.id;
          seleccion.posicion = posicion;
          seleccion.opcion = componente.opciones.find((item) => item.id === Number(seleccion.producto));
          if (seleccion.opcion) editarInsumos(seleccion, bloque);
          contenido.append(bloque);
          indice += 1;
        }
      });
    }

    dibujar();
    dialogo.showModal();
    $("combo-cancelar").onclick = () => dialogo.close();
    $("combo-guardar").onclick = () => {
      if (estado.some((seleccion) => !seleccion.opcion)) {
        error.textContent = "Elige un producto para cada unidad del combo.";
        error.hidden = false;
        return;
      }
      if (estado.some((seleccion) => seleccion.insumos_extra.some((extra) => !extra.insumo || !extra.cantidad)
          || seleccion.agregados.some((extra) => !extra.agregado || !Number.isInteger(Number(extra.cantidad))
            || Number(extra.cantidad) < 1))) {
        error.textContent = "Completa o quita las filas de ingredientes y agregados extra.";
        error.hidden = false;
        return;
      }
      guardar(estado.map(({ opcion, ...seleccion }) => seleccion));
      dialogo.close();
      pintar();
    };
  }

  function dibujarOpciones(elemento, opciones, tipo) {
    const grilla = $(elemento);
    opciones.forEach((opcion) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "btn producto";
      const n = document.createElement("span"); n.textContent = opcion.nombre;
      const pr = document.createElement("small"); pr.textContent = clp(opcion.precio);
      b.append(n, pr);
      b.addEventListener("click", () => {
        if (tipo === "producto" && opcion.componentes.length) {
          tocar();
          abrirConfiguracion(opcion, null, (config) => {
            const key = `producto:${opcion.id}`;
            const unidades = configuraciones.get(key) || [];
            if (unidades.length >= 99) return;
            unidades.push(config); configuraciones.set(key, unidades);
            carrito.set(key, unidades.length);
          });
        } else if (tipo === "producto") agregarProducto(opcion);
        else agregarAgregado(opcion);
      });
      grilla.append(b);
    });
  }
  dibujarOpciones("productos", productos, "producto");
  dibujarOpciones("agregados", agregados, "agregado");

  function pintar() {
    const ul = $("lineas"); ul.replaceChildren();
    let total = 0;
    if (!carrito.size) { const li = document.createElement("li"); li.className = "suave"; li.textContent = "Aún no hay productos."; ul.append(li); }
    carrito.forEach((cantidad, key) => {
      const [tipo, id] = key.split(":");
      const opciones = tipo === "producto" ? productos : agregados;
      const opcion = opciones.find((x) => x.id === Number(id));
      const esCombo = tipo === "producto" && opcion.componentes.length > 0;
      const unidades = esCombo ? (configuraciones.get(key) || []) : [];
      const cant = esCombo ? unidades.length : cantidad;
      const valorExtras = unidades.reduce((suma, unidad) => suma + unidad.reduce((subtotal, eleccion) =>
        subtotal + eleccion.agregados.reduce((n, extra) => {
          const agregado = agregados.find((a) => a.id === Number(extra.agregado));
          return n + (agregado ? agregado.precio * Number(extra.cantidad) : 0);
        }, 0), 0), 0);
      total += opcion.precio * cant + valorExtras;
      const nombre = tipo === "agregado" ? `+ ${opcion.nombre}` : opcion.nombre;
      const li = document.createElement("li");
      const nom = document.createElement("span"); nom.textContent = nombre;
      const ctl = document.createElement("span"); ctl.className = "ctl";
      const menos = btn("−", `Quitar uno de ${nombre}`, () => {
        if (esCombo) {
          unidades.pop();
          if (!unidades.length) { configuraciones.delete(key); carrito.delete(key); }
          else carrito.set(key, unidades.length);
        } else if (cant > 1) carrito.set(key, cant - 1);
        else carrito.delete(key);
        pintar();
      });
      const q = document.createElement("b"); q.textContent = cant;
      const mas = btn("+", `Agregar uno de ${nombre}`, () => {
        if (esCombo) {
          if (unidades.length < 99) abrirConfiguracion(opcion, null, (config) => {
            unidades.push(config); carrito.set(key, unidades.length);
          });
        } else carrito.set(key, Math.min(99, cant + 1));
        if (!esCombo) pintar();
      });
      mas.disabled = cant >= 99;
      ctl.append(menos, q, mas);
      const sub = document.createElement("span"); sub.className = "num";
      sub.textContent = clp(opcion.precio * cant + valorExtras);
      li.append(nom, ctl, sub);

      if (esCombo) {
        const configuracionesEl = document.createElement("div"); configuracionesEl.className = "combo-resumen";
        unidades.forEach((unidad, indice) => {
          const linea = document.createElement("div"); linea.className = "combo-resumen-unidad";
          const texto = document.createElement("span");
          texto.textContent = unidad.map((eleccion) => {
            const componente = opcion.componentes.find((c) => c.id === eleccion.componente);
            const producto = componente.opciones.find((p) => p.id === Number(eleccion.producto));
            const sin = eleccion.omitir.map((pk) => producto.receta.find((r) => r.id === pk)?.nombre).filter(Boolean);
            const extrasInsumo = eleccion.insumos_extra.map((extra) =>
              insumos.find((i) => i.id === Number(extra.insumo))?.nombre).filter(Boolean);
            const extrasAgregado = eleccion.agregados.map((extra) =>
              agregados.find((a) => a.id === Number(extra.agregado))?.nombre).filter(Boolean);
            const cambios = [...sin.map((n) => `sin ${n}`), ...extrasInsumo, ...extrasAgregado];
            return `${componente.nombre}: ${producto.nombre}${cambios.length ? ` (${cambios.join(", ")})` : ""}`;
          }).join(" · ");
          const editar = btn("Editar", `Editar la unidad ${indice + 1} de ${nombre}`, () => {
            abrirConfiguracion(opcion, unidades[indice], (actualizada) => { unidades[indice] = actualizada; });
          });
          linea.append(texto, editar); configuracionesEl.append(linea);
        });
        li.append(configuracionesEl);
      }
      ul.append(li);
    });
    if (canalActual() === "domicilio") total += Number($("f-denvio").value) || 0;
    $("total").textContent = clp(total);
    validar();
  }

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
    if (![...carrito.keys()].some((key) => key.startsWith("producto:"))) return "Agrega al menos un producto.";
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

  $("enviar").addEventListener("click", async () => {
    const c = canalActual(); const err = $("error"); err.hidden = true;
    const datos = c === "retiro" ? { nombre: $("f-retiro").value }
      : { nombre: $("f-dnombre").value, telefono: $("f-dtel").value, direccion: $("f-ddir").value, envio: $("f-denvio").value };
    $("enviar").disabled = true;
    try {
      const lineas = [...carrito];
      const r = await fetch("/api/pedidos/", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
        body: JSON.stringify({
          canal: c, datos, observaciones: $("f-obs").value,
          items: lineas.filter(([key]) => key.startsWith("producto:"))
            .map(([key, cantidad]) => {
              const configuracion = configuraciones.get(key);
              return {
                producto: Number(key.split(":")[1]), cantidad,
                ...(configuracion ? { configuraciones: configuracion } : {}),
              };
            }),
          agregados: lineas.filter(([key]) => key.startsWith("agregado:"))
            .map(([key, cantidad]) => ({ agregado: Number(key.split(":")[1]), cantidad })),
        }) });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || "No se pudo enviar el pedido.");
      const seg = Math.round((Date.now() - inicio) / 1000);
      $("cronometro").textContent = `Pedido #${d.id} enviado a cocina en ${seg} s` + (seg <= 30 ? "." : " (la meta es 30 s).");
      carrito.clear(); configuraciones.clear(); inicio = null;
      document.querySelectorAll('input[name="canal"]').forEach((x) => (x.checked = false));
      document.querySelectorAll(".datos input, #f-obs").forEach((i) => (i.value = i.id === "f-denvio" ? "0" : ""));
      $("datos-canal").hidden = true; pintar();
    } catch (e) { err.textContent = e.message; err.hidden = false; validar(); }
  });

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
