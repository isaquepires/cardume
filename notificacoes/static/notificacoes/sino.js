// The bell: asks now and then how many notifications are waiting, and shows the number, on the installed app's icon too.
(() => {
  "use strict";
  const sino = document.querySelector(".sino[data-endereco]");
  if (!sino) return;
  const INTERVALO = 60 * 1000;
  const total = sino.querySelector(".sino-total");
  let ultima = Date.now();

  function noIcone(quantas) {
    (quantas ? navigator.setAppBadge?.(quantas) : navigator.clearAppBadge?.())?.catch(() => {});
  }

  async function conferir() {
    ultima = Date.now();
    try {
      const resposta = await fetch(sino.dataset.endereco, { redirect: "manual" });
      if (!resposta.ok) return;
      const dados = await resposta.json();
      total.textContent = dados.total;
      total.toggleAttribute("data-zero", dados.total === 0);
      noIcone(dados.total);
    } catch {
      // no connection: tries again at the next turn
    }
  }

  noIcone(Number(total.textContent));
  setInterval(() => { if (!document.hidden) conferir(); }, INTERVALO);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && Date.now() - ultima > INTERVALO) conferir(); });
  // back from a notification to the list: the browser may show the page as it was
  window.addEventListener("pageshow", (evento) => { if (evento.persisted) conferir(); });
})();
