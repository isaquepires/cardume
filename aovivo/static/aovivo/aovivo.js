// Live updates: a page whose regions say what they show (data-ao-vivo="fluxo-12", with an id) asks every few seconds
// whether it changed. When it did, the script gets the same page again and changes, in the one on the screen, only
// what is different: what the person is writing, the open boxes, the ticked cards and the focus stay as they are.
(() => {
  "use strict";

  const { endereco, desde, segundos, aviso } = document.currentScript.dataset;
  const regioes = () => [...document.querySelectorAll("[data-ao-vivo][id]")];
  const assunto = regioes()[0]?.dataset.aoVivo;
  if (!assunto) return;

  const INTERVALO = Number(segundos) * 1000;
  const PAUSA = 1500; // after a click or a key: what the person has just done may still be on its way to the server
  const SEM_USO = 10 * 60 * 1000; // a page left open is asked about less often
  let versao = null;
  let relogio = 0;
  let conferindo = false;
  let parado = false;
  let ultimoGesto = 0;

  // what screen readers hear when something on the page changes by itself
  const falado = document.createElement("p");
  falado.className = "oculto";
  falado.setAttribute("role", "status");
  document.body.append(falado);

  for (const gesto of ["pointerdown", "pointerup", "keydown", "drop", "dragend", "submit", "change"]) {
    document.addEventListener(gesto, () => { ultimoGesto = Date.now(); }, { capture: true, passive: true });
  }
  const ocupado = () => Date.now() - ultimoGesto < PAUSA || document.querySelector(".arrastando, .htmx-request") !== null;

  function marcar(espera) {
    clearTimeout(relogio);
    if (!parado && !document.hidden) relogio = setTimeout(conferir, espera);
  }

  function proxima() {
    const vezes = Date.now() - ultimoGesto > SEM_USO && performance.now() > SEM_USO ? 6 : 1;
    return INTERVALO * vezes * (0.9 + Math.random() * 0.2); // not every open page at the same instant
  }

  async function conferir() {
    if (conferindo) return;
    conferindo = true;
    let espera = proxima();
    try {
      const consulta = new URLSearchParams(versao === null ? { assunto, desde } : { assunto, versao });
      const resposta = await fetch(`${endereco}?${consulta}`, { redirect: "manual" });
      if (resposta.ok) {
        const dados = await resposta.json();
        if (!dados.mudou || (await atualizar())) versao = dados.versao;
        else espera = 1000;
      } else if (resposta.status < 500) {
        parado = true; // signed out, or what the page shows is gone or out of reach: it stays as it is
      }
    } catch {
      // no connection, or an error in the server: tries again at the next turn
    }
    conferindo = false;
    marcar(espera);
  }

  /** Brings the page up to date. False when it has to wait: the person is in the middle of something. */
  async function atualizar() {
    if (ocupado()) return false;
    const comecou = Date.now();
    const resposta = await fetch(window.location.href, { redirect: "manual" });
    if (!resposta.ok) {
      parado = resposta.status < 500;
      throw new Error(String(resposta.status));
    }
    const nova = new DOMParser().parseFromString(await resposta.text(), "text/html");
    if (ocupado() || ultimoGesto >= comecou) return false;
    let mudados = 0;
    for (const regiao of regioes()) {
      const novaRegiao = nova.getElementById(regiao.id);
      if (novaRegiao) mudados += igualarRegiao(regiao, novaRegiao);
    }
    if (mudados) {
      falado.textContent = ""; // the same text twice in a row would not be read again
      setTimeout(() => { falado.textContent = aviso; }, 100);
    }
    // getting the page used up the notices it had for the person
    const avisos = nova.querySelector(".avisos");
    if (avisos && !document.querySelector(".avisos")) document.getElementById("conteudo").before(document.importNode(avisos, true));
    document.dispatchEvent(new CustomEvent("cardume:atualizado"));
    return true;
  }

  /** Makes the region equal to the new one, and returns how many cards, tasks or lines of it changed. */
  function igualarRegiao(regiao, nova) {
    const porId = new Map([...regiao.querySelectorAll("[id]")].map((no) => [no.id, no]));
    const mudados = new Set();
    const escolhas = [...regiao.querySelectorAll("select")].filter(mexido).map((campo) => [campo, campo.value]);
    const foco = regiao.contains(document.activeElement) ? document.activeElement : null;

    const mudou = (no) => {
      const item = (no.nodeType === Node.ELEMENT_NODE ? no : no.parentElement)?.closest(".capa, .tarefa, .evento, tbody tr");
      if (item && regiao.contains(item)) mudados.add(item);
    };

    function igualar(velho, novo) {
      if (velho.isEqualNode(novo)) return;
      if (velho.nodeType !== Node.ELEMENT_NODE) {
        velho.nodeValue = novo.nodeValue;
        mudou(velho);
        return;
      }
      if (velho.name === "csrfmiddlewaretoken") return; // different in every page, and all of them work
      if (igualarAtributos(velho, novo)) mudou(velho);
      igualarFilhos(velho, novo);
    }

    function igualarFilhos(velho, novo) {
      const queridos = new Set([...novo.children].map((filho) => filho.id).filter(Boolean));
      let atual = velho.firstChild;
      const pularSobras = () => {
        while (atual && atual.id && !queridos.has(atual.id)) {
          const sobra = atual;
          atual = atual.nextSibling;
          sobra.remove(); // still in porId: another column may want it
        }
      };
      for (const querido of [...novo.childNodes]) {
        pularSobras();
        const par = querido.id ? porId.get(querido.id) : procurar(atual, querido);
        if (par && par.nodeName === querido.nodeName && !par.contains(velho)) {
          const veioDeFora = par.parentNode !== velho;
          // blanks on the way are dropped, rather than moving a card that is already in its place
          while (!veioDeFora && atual && atual !== par && atual.nodeType === Node.TEXT_NODE) {
            const branco = atual;
            atual = atual.nextSibling;
            branco.remove();
            pularSobras();
          }
          if (par === atual) atual = atual.nextSibling;
          else velho.insertBefore(par, atual);
          igualar(par, querido);
          if (veioDeFora) mudou(par);
        } else {
          const criado = document.importNode(querido, true);
          velho.insertBefore(criado, atual);
          mudou(criado);
        }
      }
      while (atual) {
        const sobra = atual;
        atual = atual.nextSibling;
        sobra.remove();
      }
    }

    igualarFilhos(regiao, nova);

    // the options' new marks may have undone what the person chose and has not sent yet
    for (const [campo, valor] of escolhas) {
      if (campo.isConnected && [...campo.options].some((opcao) => opcao.value === valor)) campo.value = valor;
    }
    if (foco && foco.isConnected && foco !== document.activeElement) foco.focus({ preventScroll: true });
    window.htmx?.process(regiao);
    const visiveis = [...mudados].filter((item) => item.isConnected);
    for (const item of visiveis) {
      item.classList.add("mudou");
      setTimeout(() => item.classList.remove("mudou"), 2500);
    }
    return visiveis.length;
  }

  /** The next element without an id that can become this one. */
  function procurar(no, querido) {
    while (no && (no.nodeName !== querido.nodeName || no.id)) no = no.nextSibling;
    return no;
  }

  function igualarAtributos(velho, novo) {
    // the field being written in is left alone
    if (velho === document.activeElement && velho.matches("input, textarea, select")) return false;
    let mudou = false;
    for (const { name, value } of [...novo.attributes]) {
      if (name === "open" || velho.getAttribute(name) === value) continue;
      velho.setAttribute(name, value);
      mudou = true;
    }
    for (const { name } of [...velho.attributes]) {
      if (name === "open" || novo.hasAttribute(name)) continue; // which boxes are open is the person's business
      velho.removeAttribute(name);
      mudou = true;
    }
    return mudou;
  }

  function mexido(campo) {
    const opcoes = [...campo.options];
    return opcoes.some((opcao) => opcao.defaultSelected)
      ? opcoes.some((opcao) => opcao.selected !== opcao.defaultSelected)
      : campo.selectedIndex > 0;
  }

  document.addEventListener("visibilitychange", () => marcar(document.hidden ? INTERVALO : 200));
  window.addEventListener("online", () => marcar(200));
  marcar(INTERVALO);
})();
