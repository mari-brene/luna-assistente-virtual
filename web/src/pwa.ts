// Service worker e comandos pela URL.
// O site não é instalável pelo navegador: o app oficial é o APK (pasta android/), que abre este mesmo site.

export function registrarServiceWorker(): void {
  if (!("serviceWorker" in navigator) || !import.meta.env.PROD) return;
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((erro) => console.warn("Service worker não registrado:", erro));
  });
}

/** Comando vindo pela URL (?comando=...), lido uma vez; ?comando e ?origem (ex.: origem=android) saem da URL. */
export function comandoDoAtalho(): string | null {
  const parametros = new URLSearchParams(window.location.search);
  const comando = parametros.get("comando");
  if (parametros.has("comando") || parametros.has("origem")) {
    window.history.replaceState(null, "", window.location.pathname);
  }
  return comando?.trim() ? comando.trim().slice(0, 200) : null;
}
