/* Agrega filas clonando la fila vacía del formset de Django: receta del producto y componentes del combo. */
(() => {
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
})();
