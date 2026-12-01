(() => {
  const boton = document.getElementById("mas-componentes");
  if (!boton) return;

  const lista = document.getElementById("filas-componentes");
  const total = document.getElementById("id_componentes-TOTAL_FORMS");
  const template = document.getElementById("componente-vacio");
  if (!lista || !total || !template) return;

  function enlazarQuitar(fila) {
    const eliminar = fila.querySelector('input[type="checkbox"][name$="-DELETE"]');
    if (eliminar) eliminar.addEventListener("change", () => { fila.hidden = eliminar.checked; });
  }
  lista.querySelectorAll(".fila-componente").forEach(enlazarQuitar);

  boton.addEventListener("click", () => {
    if (Number(total.value) >= 99) return;
    const indice = Number(total.value);
    lista.insertAdjacentHTML("beforeend", template.innerHTML.replaceAll("__prefix__", indice));
    enlazarQuitar(lista.lastElementChild);
    total.value = String(indice + 1);
  });
})();
