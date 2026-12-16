/*
 * Service worker da Luna: deixa o site (e o app Android, que abre o site) rápido e funcionando sem internet.
 * O site em si não é instalável pelo navegador: o app oficial é o APK (pasta android/).
 *
 * - Navegação (abrir o app): rede primeiro; sem rede, a última versão guardada.
 * - Arquivos com hash do Vite (/assets/*): cache primeiro (nunca mudam).
 * - Demais arquivos do próprio site (ícones): cache, atualizando em segundo plano.
 * - A API (outro domínio) NUNCA passa por aqui: respostas da Luna são sempre ao vivo.
 *
 * Ao mudar a estratégia, troque VERSAO para descartar os caches antigos.
 */
const VERSAO = "luna-v3";
const ESSENCIAIS = ["/", "/favicon.svg"];

self.addEventListener("install", (evento) => {
  evento.waitUntil(
    caches
      .open(VERSAO)
      .then((cache) => cache.addAll(ESSENCIAIS))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil(
    caches
      .keys()
      .then((nomes) => Promise.all(nomes.filter((n) => n !== VERSAO).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

async function redePrimeiro(requisicao) {
  const cache = await caches.open(VERSAO);
  try {
    const resposta = await fetch(requisicao);
    if (resposta.ok) cache.put("/", resposta.clone()); // o app é uma página só: guarda como "/"
    return resposta;
  } catch {
    return (await cache.match("/")) || Response.error();
  }
}

async function cachePrimeiro(requisicao) {
  const cache = await caches.open(VERSAO);
  const guardada = await cache.match(requisicao);
  if (guardada) return guardada;
  const resposta = await fetch(requisicao);
  if (resposta.ok) cache.put(requisicao, resposta.clone());
  return resposta;
}

async function cacheAtualizando(requisicao) {
  const cache = await caches.open(VERSAO);
  const guardada = await cache.match(requisicao);
  const buscando = fetch(requisicao)
    .then((resposta) => {
      if (resposta.ok) cache.put(requisicao, resposta.clone());
      return resposta;
    })
    .catch(() => guardada);
  return guardada || buscando;
}

// ---------------------------------------------------------------- notificações
self.addEventListener("push", (evento) => {
  let dados = {};
  try {
    dados = evento.data ? evento.data.json() : {};
  } catch {
    dados = { corpo: evento.data ? evento.data.text() : "" };
  }
  evento.waitUntil(
    self.registration.showNotification(dados.titulo || "Luna 🌙", {
      body: dados.corpo || "Você tem um lembrete.",
      icon: "/apple-touch-icon.png",
      badge: "/favicon.svg",
      tag: dados.tag,
      renotify: Boolean(dados.tag),
      requireInteraction: true,
      vibrate: [200, 100, 200],
      data: { url: dados.url || "/" },
    }),
  );
});

self.addEventListener("notificationclick", (evento) => {
  evento.notification.close();
  const destino = new URL(evento.notification.data?.url || "/", self.location.origin).href;
  evento.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((janelas) => {
      const aberta = janelas.find((j) => j.url.startsWith(self.location.origin));
      if (aberta) return aberta.focus().then(() => aberta.navigate(destino));
      return self.clients.openWindow(destino);
    }),
  );
});

self.addEventListener("fetch", (evento) => {
  const { request } = evento;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return; // API e externos: direto

  if (request.mode === "navigate") {
    evento.respondWith(redePrimeiro(request));
  } else if (url.pathname.startsWith("/assets/")) {
    evento.respondWith(cachePrimeiro(request));
  } else {
    evento.respondWith(cacheAtualizando(request));
  }
});
