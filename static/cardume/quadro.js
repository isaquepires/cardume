// Board: drag and drop cards between the lanes, and the same from the keyboard
// (with a card face focused, Alt + left/right moves it to another column and Alt + up/down reorders it).
(() => {
  "use strict";

  const quadro = document.querySelector("[data-quadro]");
  if (!quadro) return;

  const token = document.querySelector('meta[name="csrf-token"]').content;
  const aviso = document.getElementById("aviso-do-quadro");
  let arrastado = null;
  let origem = null;
  let soltou = false;

  const listas = () => [...quadro.querySelectorAll("[data-coluna]")];
  const capasDe = (lista) => [...lista.querySelectorAll(":scope > [data-vinculo]")];

  function anunciar(texto) {
    if (aviso) aviso.textContent = texto;
  }

  // the page's texts come translated in data-texto-* attributes, with {placeholders} to fill in
  function texto(nome, valores = {}) {
    return quadro.dataset[nome].replace(/\{(\w+)\}/g, (_, chave) => valores[chave] ?? "");
  }

  function atualizarNiveis() {
    for (const lista of listas()) {
      const raia = lista.closest(".raia");
      const total = capasDe(lista).length + (Number(lista.dataset.fora) || 0);
      const limite = Number(lista.dataset.limite) || 0;
      const contagem = raia.querySelector("[data-contagem]");
      contagem.textContent = limite ? texto("textoContagem", { total, limite }) : String(total);
      raia.classList.toggle("excedida", limite > 0 && total > limite);
      raia.style.setProperty("--nivel", limite ? `${Math.min(100, (total / limite) * 100)}%` : "0%");
    }
  }

  // a lane that shows only its first cards goes on showing as many as it has on the screen, a new one included,
  // when the page is updated or loaded again
  function manterNaTela(lista) {
    if (!lista.dataset.seguinte) return;
    const endereco = new URL(window.location.href);
    endereco.searchParams.set(`ate-${lista.dataset.coluna}`, String(capasDe(lista).length));
    window.history.replaceState(window.history.state, "", endereco);
  }

  // the totals at the top of the lanes are the server's to add up: the page may show only some of the cards
  async function atualizarResumos() {
    if (!("comResumos" in quadro.dataset)) return;
    const resposta = await fetch(window.location.href, { credentials: "same-origin" }).catch(() => null);
    if (!resposta || !resposta.ok) return;
    const nova = new DOMParser().parseFromString(await resposta.text(), "text/html");
    for (const resumo of quadro.querySelectorAll(".raia-resumo")) {
      const novo = nova.getElementById(resumo.id);
      if (novo && !novo.isEqualNode(resumo)) resumo.replaceWith(document.importNode(novo, true));
    }
  }

  async function salvar(capa) {
    const lista = capa.parentElement;
    const vizinha = capa.nextElementSibling;
    manterNaTela(lista);
    const corpo = new URLSearchParams({
      coluna: lista.dataset.coluna,
      // last on the screen is not last in the lane when some of its cards are left out
      antes_de: (vizinha ? vizinha.dataset.vinculo : lista.dataset.seguinte) || "",
    });
    try {
      const resposta = await fetch(capa.dataset.mover, {
        method: "POST",
        headers: { "X-CSRFToken": token, "Content-Type": "application/x-www-form-urlencoded" },
        body: corpo,
        credentials: "same-origin",
      });
      if (!resposta.ok) throw new Error(String(resposta.status));
      anunciar(texto("textoMovido", { card: capa.dataset.titulo, coluna: lista.dataset.nome }));
      atualizarResumos();
    } catch {
      anunciar(texto("textoErro"));
      window.location.reload();
    }
  }

  function depoisDe(lista, y) {
    let melhor = { distancia: -Infinity, elemento: null };
    for (const capa of capasDe(lista)) {
      if (capa === arrastado) continue;
      const caixa = capa.getBoundingClientRect();
      const distancia = y - caixa.top - caixa.height / 2;
      if (distancia < 0 && distancia > melhor.distancia) melhor = { distancia, elemento: capa };
    }
    return melhor.elemento;
  }

  quadro.addEventListener("dragstart", (evento) => {
    const capa = evento.target.closest("[data-vinculo]");
    if (!capa) return;
    arrastado = capa;
    origem = { lista: capa.parentElement, proxima: capa.nextElementSibling };
    soltou = false;
    evento.dataTransfer.effectAllowed = "move";
    evento.dataTransfer.setData("text/plain", capa.dataset.vinculo);
    requestAnimationFrame(() => capa.classList.add("arrastando"));
  });

  quadro.addEventListener("dragover", (evento) => {
    const lista = evento.target.closest("[data-coluna]");
    if (!lista || !arrastado) return;
    if ("fechada" in lista.dataset && lista !== origem.lista) {
      // nobody puts cards in this one: the card waits where it came from, and letting it go here leaves it there
      origem.lista.insertBefore(arrastado, origem.proxima);
      atualizarNiveis();
      return;
    }
    evento.preventDefault();
    const proxima = depoisDe(lista, evento.clientY);
    if (proxima) {
      if (proxima !== arrastado.nextElementSibling) lista.insertBefore(arrastado, proxima);
    } else if (lista.lastElementChild !== arrastado) {
      lista.appendChild(arrastado);
    }
    atualizarNiveis();
  });

  quadro.addEventListener("drop", (evento) => {
    const lista = evento.target.closest("[data-coluna]");
    if (!arrastado || !lista || lista !== arrastado.parentElement) return;
    evento.preventDefault();
    soltou = true;
    const mudou = arrastado.parentElement !== origem.lista || arrastado.nextElementSibling !== origem.proxima;
    if (mudou) salvar(arrastado);
  });

  quadro.addEventListener("dragend", () => {
    if (!arrastado) return;
    arrastado.classList.remove("arrastando");
    if (!soltou) origem.lista.insertBefore(arrastado, origem.proxima);
    arrastado = null;
    atualizarNiveis();
  });

  quadro.addEventListener("keydown", (evento) => {
    const capa = evento.target.closest("[data-vinculo]");
    if (!capa || !evento.altKey || !evento.key.startsWith("Arrow")) return;
    const lista = capa.parentElement;
    const todas = listas();
    const posicao = todas.indexOf(lista);
    if (evento.key === "ArrowLeft" || evento.key === "ArrowRight") {
      const passo = evento.key === "ArrowLeft" ? -1 : 1;
      let proxima = posicao + passo;
      while (todas[proxima] && "fechada" in todas[proxima].dataset) proxima += passo;
      const destino = todas[proxima];
      if (!destino) return;
      destino.appendChild(capa);
    } else if (evento.key === "ArrowUp" && capa.previousElementSibling) {
      lista.insertBefore(capa, capa.previousElementSibling);
    } else if (evento.key === "ArrowDown" && capa.nextElementSibling) {
      lista.insertBefore(capa.nextElementSibling, capa);
    } else {
      return;
    }
    evento.preventDefault();
    capa.focus();
    atualizarNiveis();
    salvar(capa);
  });

  // a card created from the lane's field arrives through HTMX: recompute the levels and clear the field
  document.body.addEventListener("htmx:afterSwap", (evento) => {
    if (evento.detail.target.matches("[data-coluna]")) manterNaTela(evento.detail.target);
    atualizarNiveis();
  });
  document.body.addEventListener("htmx:afterRequest", (evento) => {
    const form = evento.detail.elt;
    if (form.matches && form.matches(".novo-card") && evento.detail.successful) form.reset();
  });

  // someone else's change reached the page (the aovivo module)
  document.addEventListener("cardume:atualizado", atualizarNiveis);

  atualizarNiveis();
})();
