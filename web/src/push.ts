// Notificações push dos lembretes com hora: pede permissão, inscreve o aparelho e avisa a API.

import { chavePush, inscreverPush } from "./api";

export type ResultadoAvisos = "ativado" | "negado" | "indisponivel";

function deBase64Url(texto: string): Uint8Array<ArrayBuffer> {
  const base64 = (texto + "=".repeat((4 - (texto.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const bruto = atob(base64);
  const bytes = new Uint8Array(new ArrayBuffer(bruto.length));
  for (let i = 0; i < bruto.length; i++) bytes[i] = bruto.charCodeAt(i);
  return bytes;
}

/** Estado da permissão: "default" = ainda não perguntou (precisa de um toque para perguntar). */
export const permissaoAvisos = (): NotificationPermission | "indisponivel" =>
  pushSuportado() ? Notification.permission : "indisponivel";

export const pushSuportado = (): boolean =>
  "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

export async function ativarAvisos(sessaoId: string | null): Promise<ResultadoAvisos> {
  if (!pushSuportado()) return "indisponivel";
  const permissao = Notification.permission === "default" ? await Notification.requestPermission() : Notification.permission;
  if (permissao !== "granted") return "negado";
  try {
    const { chave } = await chavePush();
    if (!chave) return "indisponivel";
    const registro = await navigator.serviceWorker.ready;
    let inscricao = await registro.pushManager.getSubscription();
    if (inscricao) {
      // inscrição feita com outra chave do servidor não funciona mais: refaz
      const atual = inscricao.options.applicationServerKey;
      const mesma = atual && btoa(String.fromCharCode(...new Uint8Array(atual))) === btoa(String.fromCharCode(...deBase64Url(chave)));
      if (!mesma) {
        await inscricao.unsubscribe();
        inscricao = null;
      }
    }
    inscricao ??= await registro.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: deBase64Url(chave) });
    const dados = inscricao.toJSON();
    if (!dados.endpoint || !dados.keys?.p256dh || !dados.keys?.auth) return "indisponivel";
    await inscreverPush(sessaoId, dados.endpoint, dados.keys.p256dh, dados.keys.auth);
    return "ativado";
  } catch (erro) {
    console.warn("Não consegui ativar as notificações:", erro);
    return "indisponivel";
  }
}

/** Se o aparelho já está inscrito, confirma de novo na API (ex.: depois do login, para ir para a conta). */
export async function reconfirmarAvisos(sessaoId: string | null): Promise<void> {
  if (!pushSuportado() || Notification.permission !== "granted") return;
  const registro = await navigator.serviceWorker.getRegistration();
  if (registro && (await registro.pushManager.getSubscription())) await ativarAvisos(sessaoId);
}
