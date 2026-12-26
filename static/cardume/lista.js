// The flow list: the box in the table's header marks or unmarks every card for the bulk actions.
(function () {
  "use strict";
  const todos = document.querySelector("[data-marcar-todos]");
  if (!todos) return;
  const caixas = () => Array.from(document.querySelectorAll("input[name='vinculos']"));
  todos.addEventListener("change", () => caixas().forEach((caixa) => { caixa.checked = todos.checked; }));
  const contar = () => {
    const marcadas = caixas().filter((caixa) => caixa.checked).length;
    todos.checked = marcadas > 0 && marcadas === caixas().length;
    todos.indeterminate = marcadas > 0 && marcadas < caixas().length;
  };
  document.addEventListener("change", (evento) => { if (evento.target.name === "vinculos") contar(); });
  // someone else's change reached the page (the aovivo module)
  document.addEventListener("cardume:atualizado", contar);
})();
