// Registro do service worker e convite de instalação (PWA).

import { useEffect, useState } from "react";

export function registrarServiceWorker(): void {
  if (!("serviceWorker" in navigator) || !import.meta.env.PROD) return;
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((erro) => console.warn("Service worker não registrado:", erro));
  });
}

// O evento não está nos tipos padrão do TypeScript
interface EventoInstalacao extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

const rodandoComoApp = (): boolean =>
  window.matchMedia?.("(display-mode: standalone)").matches ||
  (navigator as Navigator & { standalone?: boolean }).standalone === true;

/** Devolve uma função para instalar o app, ou null quando o navegador não oferece (ou já está instalado). */
export function usarInstalacao(): (() => Promise<void>) | null {
  const [evento, setEvento] = useState<EventoInstalacao | null>(null);

  useEffect(() => {
    if (rodandoComoApp()) return;
    const aoOferecer = (e: Event) => {
      e.preventDefault(); // nós mostramos o botão na hora certa
      setEvento(e as EventoInstalacao);
    };
    const aoInstalar = () => setEvento(null);
    window.addEventListener("beforeinstallprompt", aoOferecer);
    window.addEventListener("appinstalled", aoInstalar);
    return () => {
      window.removeEventListener("beforeinstallprompt", aoOferecer);
      window.removeEventListener("appinstalled", aoInstalar);
    };
  }, []);

  if (!evento) return null;
  return async () => {
    await evento.prompt();
    await evento.userChoice;
    setEvento(null); // o evento só pode ser usado uma vez
  };
}

/** Comando vindo de um atalho do app (?comando=...), lido uma vez e retirado da URL. */
export function comandoDoAtalho(): string | null {
  const parametros = new URLSearchParams(window.location.search);
  const comando = parametros.get("comando");
  if (parametros.has("comando") || parametros.has("origem")) {
    window.history.replaceState(null, "", window.location.pathname);
  }
  return comando?.trim() ? comando.trim().slice(0, 200) : null;
}
