// Every page: the menus that drop from a button (<details class="suspenso">) close on a click outside them or on
// Escape, as menus do.
(function () {
  "use strict";
  const menus = () => document.querySelectorAll("details.suspenso[open]");
  document.addEventListener("click", (evento) => {
    menus().forEach((menu) => { if (!menu.contains(evento.target)) menu.open = false; });
  });
  document.addEventListener("keydown", (evento) => {
    if (evento.key !== "Escape") return;
    menus().forEach((menu) => { menu.open = false; menu.querySelector("summary").focus(); });
  });
})();

// The side menu: the button that closes the list of flows, and the groups of flows closed one by one. Both stay as the
// person left them: the list in a cookie, for the server to draw the page already without it, and the groups here.
(function () {
  "use strict";
  const botao = document.getElementById("alternar-fluxos");
  botao?.addEventListener("click", () => {
    const fechada = document.body.classList.toggle("fluxos-recolhidos");
    botao.setAttribute("aria-expanded", String(!fechada));
    document.cookie = `menu=${fechada ? "recolhido" : "aberto"}; path=/; max-age=31536000; samesite=lax`;
  });

  const grupos = document.querySelectorAll("[data-grupo]");
  if (!grupos.length) return;
  const CHAVE = "cardume:grupos-fechados";
  let fechados = [];
  try {
    fechados = JSON.parse(localStorage.getItem(CHAVE)) || [];
  } catch {
    // storage blocked by the browser: the groups just open again on the next page
  }
  for (const grupo of grupos) {
    const { grupo: chave } = grupo.dataset;
    // the group with the flow on the screen opens anyway
    if (fechados.includes(chave) && !grupo.querySelector("[aria-current]")) grupo.open = false;
    grupo.querySelector("summary").addEventListener("click", () => {
      // before the browser opens or closes it
      fechados = fechados.filter((outra) => outra !== chave);
      if (grupo.open) fechados.push(chave);
      try {
        localStorage.setItem(CHAVE, JSON.stringify(fechados));
      } catch {
        // see above
      }
    });
  }
})();

// Comment boxes (data-mencoes): typing @ suggests the people to call, from the page's list of names.
(function () {
  "use strict";
  const dados = document.getElementById("nomes-para-mencionar");
  if (!dados) return;
  const nomes = JSON.parse(dados.textContent);
  const simples = (texto) => texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  // out of the timeline, which the live updates rewrite
  const lista = document.createElement("ul");
  lista.className = "nomes-sugeridos";
  lista.id = "nomes-sugeridos";
  lista.setAttribute("role", "listbox");
  lista.hidden = true;
  document.body.append(lista);
  let caixa = null;
  let inicio = 0; // where the @ is
  let atual = 0;

  function fechar() {
    lista.hidden = true;
    caixa?.removeAttribute("aria-activedescendant");
    caixa?.removeAttribute("aria-controls");
    caixa = null;
  }

  function marcar(qual) {
    atual = (qual + lista.children.length) % lista.children.length;
    [...lista.children].forEach((item, i) => item.setAttribute("aria-selected", String(i === atual)));
    caixa.setAttribute("aria-activedescendant", lista.children[atual].id);
  }

  function escolher(nome) {
    const campo = caixa;
    campo.setRangeText(`@${nome} `, inicio, campo.selectionStart, "end");
    fechar();
    campo.focus();
  }

  function sugerir(campo) {
    const antes = campo.value.slice(0, campo.selectionStart);
    const achado = /(^|[\s([{"'*_~])@([^\s@][^@\n]{0,40})?$/.exec(antes);
    const busca = simples(achado?.[2] ?? "");
    const achados = achado
      ? nomes.filter((nome) => simples(nome).startsWith(busca) || simples(nome).split(" ").some((parte) => parte.startsWith(busca)))
      : [];
    // a name written to the end, or a sentence that goes on after it, needs no more help
    if (!achados.length || achados.some((nome) => simples(nome) + " " === busca)) return fechar();
    caixa = campo;
    inicio = antes.lastIndexOf("@");
    lista.replaceChildren(...achados.slice(0, 7).map((nome, i) => {
      const item = document.createElement("li");
      item.id = `nome-sugerido-${i}`;
      item.setAttribute("role", "option");
      item.textContent = nome;
      return item;
    }));
    const lugar = campo.getBoundingClientRect();
    lista.style.left = `${lugar.left + window.scrollX}px`;
    lista.style.top = `${lugar.bottom + window.scrollY}px`;
    lista.hidden = false;
    campo.setAttribute("aria-controls", lista.id);
    marcar(0);
  }

  document.addEventListener("input", (evento) => {
    if (evento.target.matches?.("textarea[data-mencoes]")) sugerir(evento.target);
  });
  document.addEventListener("keydown", (evento) => {
    if (!caixa || evento.target !== caixa || evento.isComposing) return;
    if (evento.key === "ArrowDown") marcar(atual + 1);
    else if (evento.key === "ArrowUp") marcar(atual - 1);
    else if (evento.key === "Enter" || evento.key === "Tab") escolher(lista.children[atual].textContent);
    else if (evento.key === "Escape") fechar();
    else return;
    evento.preventDefault();
  });
  // before the box loses the focus
  lista.addEventListener("pointerdown", (evento) => {
    evento.preventDefault();
    const item = evento.target.closest("li");
    if (item && caixa) escolher(item.textContent);
  });
  document.addEventListener("focusout", (evento) => { if (evento.target === caixa) fechar(); });
})();
