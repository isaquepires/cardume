// Every page: the account menu (a <details>) closes on a click outside it or on Escape, as menus do.
(function () {
  "use strict";
  const menus = () => document.querySelectorAll("details.menu-da-conta[open]");
  document.addEventListener("click", (evento) => {
    menus().forEach((menu) => { if (!menu.contains(evento.target)) menu.open = false; });
  });
  document.addEventListener("keydown", (evento) => {
    if (evento.key !== "Escape") return;
    menus().forEach((menu) => { menu.open = false; menu.querySelector("summary").focus(); });
  });
})();
