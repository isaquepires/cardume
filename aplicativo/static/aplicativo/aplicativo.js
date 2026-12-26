// The installable app: registers the service worker and, on the page about it, offers to install where the browser
// lets a page do that (Chrome and Edge do; Safari and Firefox do not).
(() => {
  "use strict";

  const { trabalhador } = document.currentScript.dataset;
  if ("serviceWorker" in navigator) {
    // without it the app still installs; it only loses the page shown without a connection
    window.addEventListener("load", () => navigator.serviceWorker.register(trabalhador, { scope: "/" }).catch(() => {}));
  }

  const oferta = document.querySelector("[data-instalar]");
  if (!oferta) return;
  let pedido = null;
  window.addEventListener("beforeinstallprompt", (evento) => {
    evento.preventDefault();
    pedido = evento;
    oferta.hidden = false;
  });
  oferta.querySelector("button").addEventListener("click", async () => {
    if (!pedido) return;
    pedido.prompt();
    await pedido.userChoice;
    // each offer can be used only once
    pedido = null;
    oferta.hidden = true;
  });
})();
