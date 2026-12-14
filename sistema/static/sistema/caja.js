// Pantalla de Caja: confirmaciones y ayudas sin código en línea (requisito de la CSP, hallazgo H-03).
document.addEventListener("click", (e) => {
  const boton = e.target.closest("[data-confirmar]");
  if (!boton) return;
  if (boton.form && !boton.form.reportValidity()) { e.preventDefault(); return; }
  if (!confirm(boton.dataset.confirmar)) e.preventDefault();
});

// Al elegir un pedido para anular, «Reponer ingredientes» se marca sola si la cocina aún no lo empezaba.
document.querySelectorAll("select[data-marca-reponer]").forEach((select) => {
  select.addEventListener("change", () => {
    const opcion = select.selectedOptions[0];
    select.form.reponer.checked = !!opcion && opcion.dataset.sinPreparar === "1";
  });
});
