/*
 * Service worker da Luna (PWA).
 *
 * - Navegação (abrir o app): rede primeiro; sem rede, a última versão guardada.
 * - Arquivos com hash do Vite (/assets/*): cache primeiro (nunca mudam).
 * - Demais arquivos do próprio site (ícones, manifesto): cache, atualizando em segundo plano.
 * - A API (outro domínio) NUNCA passa por aqui: respostas da Luna são sempre ao vivo.
 *
 * Ao mudar a estratégia, troque VERSAO para descartar os caches antigos.
 */
const VERSAO = "luna-v1";
const ESSENCIAIS = ["/", "/manifest.webmanifest", "/favicon.svg", "/icons/icon-192.png", "/icons/icon-512.png"];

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
