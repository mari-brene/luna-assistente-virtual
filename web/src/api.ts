import { tokenAtual } from "./conta";
import type { Coordenadas } from "./localizacao";
import type { Habilidade, RespostaLuna } from "./tipos";

const BASE = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");
const TEMPO_LIMITE_MS = 60_000; // cobre o "acordar" do servidor gratuito e respostas da IA

export class ErroApi extends Error {
  constructor(
    message: string,
    readonly status?: number,
  ) {
    super(message);
    this.name = "ErroApi";
  }
}

/** Chamado quando a conta deixa de valer (token recusado mesmo depois de renovar). */
let aoPerderConta: () => void = () => undefined;
export const quandoPerderConta = (funcao: () => void) => {
  aoPerderConta = funcao;
};

async function requisitar<T>(caminho: string, init?: RequestInit, tentativa = 0): Promise<T> {
  const controle = new AbortController();
  const relogio = setTimeout(() => controle.abort(), TEMPO_LIMITE_MS);
  try {
    const token = await tokenAtual(tentativa > 0);
    const resposta = await fetch(`${BASE}${caminho}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...init?.headers,
      },
      signal: controle.signal,
    });
    if (resposta.status === 401 && token) {
      clearTimeout(relogio);
      if (tentativa === 0) return requisitar<T>(caminho, init, 1); // renova o token e tenta de novo
      aoPerderConta();
      throw new ErroApi("Sua sessão expirou. Entre de novo na sua conta.", 401);
    }
    if (!resposta.ok) {
      let detalhe = `Erro ${resposta.status}`;
      try {
        const corpo = await resposta.json();
        if (typeof corpo?.detail === "string") detalhe = corpo.detail;
      } catch {
        /* corpo não é JSON */
      }
      throw new ErroApi(detalhe, resposta.status);
    }
    return (await resposta.json()) as T;
  } catch (erro) {
    if (erro instanceof ErroApi) throw erro;
    throw new ErroApi("Não consegui falar com o servidor da Luna.");
  } finally {
    clearTimeout(relogio);
  }
}

export function iniciarSessao(sessaoId: string | null): Promise<RespostaLuna> {
  return requisitar("/api/sessoes", {
    method: "POST",
    body: JSON.stringify({ sessao_id: sessaoId }),
  });
}

export function enviarComando(
  frase: string,
  sessaoId: string | null,
  local: Coordenadas | null = null,
): Promise<RespostaLuna> {
  return requisitar("/api/comando", {
    method: "POST",
    body: JSON.stringify({ frase, sessao_id: sessaoId, ...(local ? { local } : {}) }),
  });
}

export function entrarNaConta(sessaoId: string | null): Promise<{ email: string; lembretes_trazidos: number }> {
  return requisitar("/api/conta/entrar", { method: "POST", body: JSON.stringify({ sessao_id: sessaoId }) });
}

export function chavePush(): Promise<{ chave: string | null }> {
  return requisitar("/api/push/chave");
}

export function inscreverPush(sessaoId: string | null, endpoint: string, p256dh: string, auth: string): Promise<unknown> {
  return requisitar("/api/push/inscrever", {
    method: "POST",
    body: JSON.stringify({ sessao_id: sessaoId, endpoint, keys: { p256dh, auth } }),
  });
}

export const URL_API = BASE;

export function infoVoz(): Promise<{ ligada: boolean }> {
  return requisitar("/api/voz/info");
}

export function listarHabilidades(): Promise<Habilidade[]> {
  return requisitar("/api/habilidades");
}
