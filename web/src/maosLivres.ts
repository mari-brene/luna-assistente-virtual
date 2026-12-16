// Modo mãos livres: o microfone fica ligado e a Luna só responde quando ouve "Luna".
//
// "Luna, que horas são?"  -> manda "que horas são?"
// "Luna" (sozinho)        -> fica atenta e a próxima frase (até 8 s) vai como comando
// Enquanto a Luna fala, a escuta pausa (senão ela ouve a si mesma).
// O Chrome encerra o reconhecimento sozinho de tempos em tempos; aqui ele é religado.

import { type ConstrutorReconhecedor, construtor, ERROS } from "./voz";

const PALAVRA = /\b(?:luna|lua na|luana|lunna)\b[\s,.!?:;-]*/i;
const TEMPO_ATENTA_MS = 8000;

export type EstadoMaosLivres = "esperando" | "atenta" | "pausada";

export interface OpcoesMaosLivres {
  idioma?: string;
  aoComando: (texto: string) => void;
  aoEstado: (estado: EstadoMaosLivres) => void;
  aoParcial: (texto: string) => void;
  aoErro: (mensagem: string) => void;
}

export interface ControleMaosLivres {
  pausar: () => void;
  retomar: () => void;
  /** A Luna perguntou algo: a próxima frase vale como resposta, sem precisar dizer "Luna". */
  atentar: () => void;
  parar: () => void;
}

const semAcento = (t: string) => t.normalize("NFD").replace(/[̀-ͯ]/g, "");

/** Separa a palavra de ativação do comando. */
export function extrairComando(transcricao: string): { ativou: boolean; comando: string } {
  const texto = transcricao.trim();
  const achado = PALAVRA.exec(semAcento(texto)); // mesmo tamanho: NFD + remoção só tira acentos combinantes
  if (!achado) return { ativou: false, comando: "" };
  // posição no texto original: conta caracteres base até o índice do achado
  let base = 0;
  let inicio = 0;
  for (; inicio < texto.length && base < achado.index; inicio++) {
    base += semAcento(texto[inicio]).length;
  }
  let fim = inicio;
  for (let b = 0; fim < texto.length && b < achado[0].length; fim++) b += semAcento(texto[fim]).length;
  return { ativou: true, comando: texto.slice(fim).replace(/^[\s,.!?:;-]+/, "").trim() };
}

export function ligarMaosLivres(opcoes: OpcoesMaosLivres): ControleMaosLivres | null {
  const disponivel = construtor();
  if (!disponivel) {
    opcoes.aoErro("O modo mãos livres precisa de reconhecimento de voz (Chrome ou Edge).");
    return null;
  }
  const Construtor: ConstrutorReconhecedor = disponivel; // fixa o tipo (não nulo) para as funções internas
  let ativo = true;
  let pausado = false;
  let atentaAte = 0;
  let atual: InstanceType<typeof Construtor> | null = null;
  let falhasSeguidas = 0;
  let religar: number | undefined;
  let trava: WakeLockSentinel | null = null;

  const estado = () => opcoes.aoEstado(pausado ? "pausada" : Date.now() < atentaAte ? "atenta" : "esperando");

  const tela = async () => {
    // mantém a tela acesa (ex.: na cozinha, com as mãos ocupadas)
    try {
      if (ativo && document.visibilityState === "visible" && "wakeLock" in navigator) {
        trava = await navigator.wakeLock.request("screen");
      }
    } catch {
      /* sem suporte ou bateria fraca: segue sem */
    }
  };
  const aoVoltarParaTela = () => void tela();
  document.addEventListener("visibilitychange", aoVoltarParaTela);

  function tratarFinal(texto: string) {
    const { ativou, comando } = extrairComando(texto);
    if (ativou && comando) {
      atentaAte = 0;
      opcoes.aoComando(comando);
    } else if (ativou) {
      atentaAte = Date.now() + TEMPO_ATENTA_MS;
      window.setTimeout(estado, TEMPO_ATENTA_MS + 50);
    } else if (Date.now() < atentaAte && texto) {
      atentaAte = 0;
      opcoes.aoComando(texto);
    }
    estado();
  }

  function iniciar() {
    if (!ativo || pausado) return;
    const rec = new Construtor();
    atual = rec;
    rec.lang = opcoes.idioma ?? "pt-BR";
    rec.continuous = true;
    rec.interimResults = true;
    rec.onresult = (e) => {
      if (atual !== rec) return; // resultado atrasado de uma escuta já pausada
      falhasSeguidas = 0;
      let parcial = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) tratarFinal(r[0].transcript.trim());
        else parcial += r[0].transcript;
      }
      // só mostra o que está ouvindo depois do "Luna" (ou quando atenta): o resto é conversa alheia
      opcoes.aoParcial(Date.now() < atentaAte || PALAVRA.test(semAcento(parcial)) ? parcial : "");
    };
    rec.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed" || e.error === "audio-capture") {
        opcoes.aoErro(ERROS[e.error]);
        parar();
      } else if (e.error !== "no-speech" && e.error !== "aborted") {
        falhasSeguidas++;
      }
    };
    rec.onend = () => {
      if (atual !== rec || !ativo || pausado) return; // instância antiga ou pausa proposital
      opcoes.aoParcial("");
      if (falhasSeguidas > 5) {
        opcoes.aoErro("O microfone parou de responder. Liguei o modo mãos livres de novo? Toque no 🎧.");
        parar();
        return;
      }
      religar = window.setTimeout(iniciar, Math.min(250 * 2 ** falhasSeguidas, 5000));
    };
    try {
      rec.start();
    } catch {
      religar = window.setTimeout(iniciar, 500);
    }
    estado();
  }

  function pausar() {
    if (pausado) return;
    pausado = true;
    window.clearTimeout(religar);
    const rec = atual;
    atual = null;
    rec?.abort();
    opcoes.aoParcial("");
    estado();
  }

  function retomar() {
    if (!ativo || !pausado) return;
    pausado = false;
    iniciar();
  }

  function parar() {
    ativo = false;
    window.clearTimeout(religar);
    const rec = atual;
    atual = null;
    rec?.abort();
    document.removeEventListener("visibilitychange", aoVoltarParaTela);
    void trava?.release().catch(() => undefined);
    trava = null;
    opcoes.aoParcial("");
  }

  void tela();
  iniciar();
  return {
    pausar,
    retomar,
    atentar: () => {
      atentaAte = Date.now() + TEMPO_ATENTA_MS;
      estado();
    },
    parar,
  };
}
