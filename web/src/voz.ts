// Voz no navegador: reconhecimento (Web Speech API) e síntese (speechSynthesis).

import type { Fala } from "./tipos";

// ---------------------------------------------------------------- reconhecimento
// A Web Speech API não está nos tipos padrão do TypeScript; declaramos só o que usamos.
interface ResultadoReconhecimento {
  isFinal: boolean;
  0: { transcript: string };
}
interface EventoReconhecimento {
  resultIndex: number;
  results: ArrayLike<ResultadoReconhecimento>;
}
interface EventoErroReconhecimento {
  error: string;
}
interface Reconhecedor {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((e: EventoReconhecimento) => void) | null;
  onerror: ((e: EventoErroReconhecimento) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
export type ConstrutorReconhecedor = new () => Reconhecedor;

export function construtor(): ConstrutorReconhecedor | null {
  const w = window as unknown as {
    SpeechRecognition?: ConstrutorReconhecedor;
    webkitSpeechRecognition?: ConstrutorReconhecedor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export const reconhecimentoDisponivel = (): boolean => construtor() !== null;

export interface OpcoesEscuta {
  idioma: string;
  aoParcial: (texto: string) => void;
  aoFinal: (texto: string) => void;
  aoTerminar: () => void;
  aoErro: (mensagem: string) => void;
}

export const ERROS: Record<string, string> = {
  "not-allowed": "Sem permissão para usar o microfone. Libere nas configurações do navegador.",
  "service-not-allowed": "O navegador bloqueou o reconhecimento de voz.",
  "audio-capture": "Não encontrei nenhum microfone.",
  network: "O reconhecimento de voz precisa de internet.",
};

/** Escuta uma frase e devolve uma função para parar. */
export function escutar(opcoes: OpcoesEscuta): () => void {
  const Construtor = construtor();
  if (!Construtor) {
    opcoes.aoErro("Seu navegador não tem reconhecimento de voz. Use o Chrome ou o Edge, ou digite.");
    opcoes.aoTerminar();
    return () => {};
  }
  const rec = new Construtor();
  rec.lang = opcoes.idioma;
  rec.interimResults = true;
  rec.continuous = false;

  rec.onresult = (e) => {
    let parcial = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const resultado = e.results[i];
      if (resultado.isFinal) {
        opcoes.aoFinal(resultado[0].transcript.trim());
        return;
      }
      parcial += resultado[0].transcript;
    }
    opcoes.aoParcial(parcial);
  };
  rec.onerror = (e) => {
    // "no-speech" e "aborted" são normais (silêncio / parou de propósito)
    if (e.error !== "no-speech" && e.error !== "aborted") {
      opcoes.aoErro(ERROS[e.error] ?? `Erro no microfone: ${e.error}`);
    }
  };
  rec.onend = () => opcoes.aoTerminar();
  rec.start();
  return () => rec.stop();
}

// --------------------------------------------------------------------- síntese
const LOCALIDADE: Record<string, string> = {
  pt: "pt-BR",
  en: "en-US",
  es: "es-ES",
  fr: "fr-FR",
  it: "it-IT",
  de: "de-DE",
};

export const localidade = (idioma: string): string => LOCALIDADE[idioma] ?? idioma;

const EMOJI = /[\p{Extended_Pictographic}\u{FE0F}\u{200D}]/gu;
export const semEmoji = (texto: string): string => texto.replace(EMOJI, "").replace(/\s{2,}/g, " ").trim();

export const sinteseDisponivel = (): boolean => "speechSynthesis" in window;

function escolherVoz(loc: string): SpeechSynthesisVoice | undefined {
  const vozes = window.speechSynthesis.getVoices();
  const doIdioma = vozes.filter((v) => v.lang.replace("_", "-").toLowerCase().startsWith(loc.toLowerCase()));
  // preferimos vozes femininas/naturais conhecidas quando existirem
  const preferidas = ["Google português do Brasil", "Francisca", "Luciana", "Microsoft Francisca"];
  return doIdioma.find((v) => preferidas.some((p) => v.name.includes(p))) ?? doIdioma[0];
}

/** Fala as falas em sequência. Resolve quando termina (ou na hora, se estiver indisponível). */
// Cada chamada a falar()/calar() ganha um número; uma fala antiga que ainda
// esteja na fila vê que o número mudou e para.
let geracao = 0;

/** Fala uma frase e resolve quando termina (com limite de tempo: o Android às vezes não avisa o fim). */
function falarUma(texto: string, idioma: string): Promise<void> {
  return new Promise((resolver) => {
    const u = new SpeechSynthesisUtterance(texto);
    u.lang = localidade(idioma);
    const voz = escolherVoz(u.lang);
    if (voz) u.voice = voz;
    u.rate = 1.05;
    const limite = window.setTimeout(resolver, Math.max(4000, texto.length * 120));
    const fim = () => {
      window.clearTimeout(limite);
      resolver();
    };
    u.onend = fim;
    u.onerror = fim;
    window.speechSynthesis.speak(u);
  });
}

/**
 * Fala as frases UMA POR VEZ. Antes de cada uma, confere `podeFalar()` (o mudo):
 * silenciar no meio da resposta interrompe o resto mesmo em navegadores em que
 * speechSynthesis.cancel() não descarta a fila (Chrome do Android).
 */
export async function falar(falas: Fala[], podeFalar: () => boolean = () => true): Promise<void> {
  if (!sinteseDisponivel() || falas.length === 0) return;
  const minha = ++geracao;
  window.speechSynthesis.cancel();
  for (const fala of falas) {
    if (minha !== geracao || !podeFalar()) return;
    const texto = semEmoji(fala.texto);
    if (texto) await falarUma(texto, fala.idioma);
  }
}

export function calar(): void {
  geracao++;
  if (sinteseDisponivel()) window.speechSynthesis.cancel();
}
