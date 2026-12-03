/* Formulario de producto: filas de receta, componentes de combo y productos personalizados de cada componente. */
(() => {
  // Clona la fila vacía de un formset de Django (receta del producto y componentes del combo).
  function agregarFilas(idBoton, idTotal, idPlantilla, idContenedor) {
    const boton = document.getElementById(idBoton);
    if (!boton) return;
    boton.addEventListener("click", () => {
      const total = document.getElementById(idTotal);
      const n = Number(total.value);
      const html = document.getElementById(idPlantilla).innerHTML.replaceAll("__prefix__", n);
      document.getElementById(idContenedor).insertAdjacentHTML("beforeend", html);
      total.value = n + 1;
    });
  }
  agregarFilas("mas-insumos", "id_recetas-TOTAL_FORMS", "fila-vacia", "filas-receta");
  agregarFilas("mas-componentes", "id_componentes-TOTAL_FORMS", "componente-vacio", "filas-componentes");

  // Productos personalizados: cada uno se envía como campos «<componente>-pers-<j>-nombre / ing_insumo / ing_cantidad».
  const opcionesInsumos = () => (document.getElementById("insumos-opciones") || { innerHTML: "" }).innerHTML;
  const filaIngrediente = (base) =>
    `<tr><td><select name="${base}-ing_insumo" aria-label="Insumo"><option value="">— Elige un insumo —</option>${opcionesInsumos()}</select></td>` +
    `<td><input name="${base}-ing_cantidad" data-tipo="decimal" inputmode="decimal" maxlength="10" placeholder="Ej: 0,05" aria-label="Cantidad"></td>` +
    `<td><button type="button" class="btn chico peligro" data-accion="quitar-ing">Quitar</button></td></tr>`;
  const tarjetaPersonalizada = (base) =>
    `<div class="pers" data-base="${base}"><input type="hidden" name="${base}-id" value="">` +
    `<div class="fila-comp"><div class="campo"><label>Nombre del producto <input name="${base}-nombre" maxlength="100" placeholder="Ej: Churrasco italiano"></label></div>` +
    `<div class="campo"><label>Detalle (opcional) <input name="${base}-detalle" maxlength="500" placeholder="Lo verá la cocina"></label></div></div>` +
    `<div class="tabla-w"><table class="tabla-ing"><thead><tr><th>Ingrediente (insumo del inventario)</th><th>Cantidad por unidad</th><th></th></tr></thead>` +
    `<tbody>${filaIngrediente(base)}</tbody></table></div>` +
    `<div class="en-linea"><button type="button" class="btn chico" data-accion="ing">+ Agregar ingrediente</button>` +
    `<button type="button" class="btn chico peligro" data-accion="quitar-pers">Quitar este producto</button></div></div>`;

  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-accion]");
    if (!b) return;
    const accion = b.dataset.accion;
    if (accion === "pers") {                       // + Crear producto personalizado (dentro de un componente)
      const comp = b.closest(".componente"), lista = comp.querySelector(".lista-pers");
      const j = Number(lista.dataset.siguiente || 0);
      lista.dataset.siguiente = j + 1;
      lista.insertAdjacentHTML("beforeend", tarjetaPersonalizada(`${comp.dataset.prefix}-pers-${j}`));
      const nombre = lista.lastElementChild.querySelector("input[name$='-nombre']"); if (nombre) nombre.focus();
    } else if (accion === "ing") {                 // + Agregar ingrediente
      const tarjeta = b.closest(".pers");
      tarjeta.querySelector("tbody").insertAdjacentHTML("beforeend", filaIngrediente(tarjeta.dataset.base));
    } else if (accion === "quitar-ing") {
      b.closest("tr").remove();
    } else if (accion === "quitar-pers") {         // al quitar la tarjeta no se envía: el servidor la elimina al guardar
      b.closest(".pers").remove();
    }
  });
})();
