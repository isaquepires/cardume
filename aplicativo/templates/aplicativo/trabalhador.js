// The app's service worker: when a page does not open for lack of a connection, it shows the one that says so.
// It keeps nothing else: the pages have the organization's data, and stay out of the device.
const GUARDADO = "aplicativo-{{ versao|escapejs }}";
const SEM_CONEXAO = "{{ endereco|escapejs }}";

self.addEventListener("install", (evento) => {
  evento.waitUntil((async () => {
    const guardado = await caches.open(GUARDADO);
    await guardado.add(new Request(SEM_CONEXAO, { cache: "reload" }));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil((async () => {
    for (const nome of await caches.keys()) {
      if (nome.startsWith("aplicativo-") && nome !== GUARDADO) await caches.delete(nome);
    }
    // the browser asks for the page while this worker wakes up, so having it does not make pages slower
    if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (evento) => {
  // sending a form is left to the browser: its own error lets the person go back to what they wrote
  if (evento.request.mode !== "navigate" || evento.request.method !== "GET") return;
  evento.respondWith((async () => {
    try {
      return (await evento.preloadResponse) || (await fetch(evento.request));
    } catch (erro) {
      const pagina = await caches.match(SEM_CONEXAO);
      if (pagina) return pagina;
      throw erro;
    }
  })());
});
