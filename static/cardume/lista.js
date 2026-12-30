// The bulk actions: a box above the list marks or unmarks every item of it. data-marcar-todos holds the name of the
// items' own boxes (the flow list's cards are its default).
(function () {
  "use strict";
  const todos = document.querySelector("[data-marcar-todos]");
  if (!todos) return;
  const nome = todos.dataset.marcarTodos || "vinculos";
  const caixas = () => Array.from(document.querySelectorAll(`input[name="${nome}"]`));
  todos.addEventListener("change", () => caixas().forEach((caixa) => { caixa.checked = todos.checked; }));
  const contar = () => {
    const marcadas = caixas().filter((caixa) => caixa.checked).length;
    todos.checked = marcadas > 0 && marcadas === caixas().length;
    todos.indeterminate = marcadas > 0 && marcadas < caixas().length;
  };
  document.addEventListener("change", (evento) => { if (evento.target.name === nome) contar(); });
  // someone else's change reached the page (the aovivo module)
  document.addEventListener("cardume:atualizado", contar);
})();
