// Recuerda qué listas están abiertas (en esta pestaña), para no perderlas al mover o editar un producto.
(() => {
  const CLAVE = "productos-listas-abiertas";
  const listas = [...document.querySelectorAll("details[data-lista]")];
  let abiertas = [];
  try { abiertas = JSON.parse(sessionStorage.getItem(CLAVE)) || []; } catch (e) { /* sin almacenamiento: todas cerradas */ }
  listas.forEach(d => {
    d.open = abiertas.includes(d.dataset.lista);
    d.addEventListener("toggle", () => {
      try { sessionStorage.setItem(CLAVE, JSON.stringify(listas.filter(x => x.open).map(x => x.dataset.lista))); } catch (e) { /* nada */ }
    });
  });
})();
