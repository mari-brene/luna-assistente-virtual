import { useCallback, useEffect, useRef, useState } from "react";
import {
  ErroApi,
  URL_API,
  entrarNaConta,
  enviarComandoAoVivo,
  infoVoz,
  iniciarSessao,
  listarHabilidades,
  quandoPerderConta,
} from "./api";
import { executarAcoes, notificar } from "./acoes";
import { Ajuda, Sugestoes } from "./componentes/Ajuda";
import { Conta } from "./componentes/Conta";
import { atualizarEmail, contaDoLink, contaGuardada, loginDisponivel, sair, type SessaoConta } from "./conta";
import { Entrada } from "./componentes/Entrada";
import { Mensagens } from "./componentes/Mensagens";
import { Timers } from "./componentes/Timers";
import { localizacaoGuardada, pedirLocalizacao, perguntaSobreClima } from "./localizacao";
import { type ControleMaosLivres, type EstadoMaosLivres, ligarMaosLivres } from "./maosLivres";
import { ativarAvisos, permissaoAvisos, reconfirmarAvisos } from "./push";
import { comandoDoAtalho } from "./pwa";
import type { Fala, Habilidade, Link, Mensagem } from "./tipos";
import { usarTimers } from "./usarTimers";
import { calar, configurarVozNeural, escutar, falar, reconhecimentoDisponivel } from "./voz";

type Status = "conectando" | "online" | "offline";
type Origem = "texto" | "voz" | "maos-livres";

const CHAVE_SESSAO = "luna:sessao";
const CHAVE_MUDO = "luna:mudo";
const DEMORA_PARA_AVISO_MS = 3500; // depois disso, provavelmente o servidor gratuito estava dormindo

// localStorage pode lançar (modo privado, cookies bloqueados): nunca deixamos isso quebrar a app
const ler = (chave: string): string | null => {
  try {
    return localStorage.getItem(chave);
  } catch {
    return null;
  }
};
const gravar = (chave: string, valor: string) => {
  try {
    localStorage.setItem(chave, valor);
  } catch {
    /* ignora */
  }
};

// login pelo link do e-mail: o Supabase volta com os tokens no #fragmento (lido uma vez, ao carregar)
const LOGIN_PELO_LINK = contaDoLink();

let contador = 0;
const novoId = () => `${Date.now()}-${contador++}`;

export function App() {
  const [mensagens, setMensagens] = useState<Mensagem[]>([]);
  const [status, setStatus] = useState<Status>("conectando");
  const [pensando, setPensando] = useState(false);
  const [ouvindo, setOuvindo] = useState(false);
  const [parcial, setParcial] = useState("");
  const [mudo, setMudo] = useState(() => ler(CHAVE_MUDO) === "1");
  const [aviso, setAviso] = useState<string | null>(null);
  const [ajudaAberta, setAjudaAberta] = useState(false);
  const [habilidades, setHabilidades] = useState<Habilidade[]>([]);
  const [acordando, setAcordando] = useState(false);
  const [contaAberta, setContaAberta] = useState(false);
  const [aoVivo, setAoVivo] = useState(""); // resposta da IA chegando aos pedaços
  const [convidarAvisos, setConvidarAvisos] = useState(false); // botão "Ativar notificações"
  const [maosLivres, setMaosLivres] = useState<EstadoMaosLivres | null>(null); // null = desligado
  const controleMaosLivres = useRef<ControleMaosLivres | null>(null);
  const [conta, setConta] = useState<SessaoConta | null>(() => LOGIN_PELO_LINK ?? contaGuardada());
  const loginPendente = useRef(LOGIN_PELO_LINK); // concluído assim que a Luna conectar

  const sessao = useRef<string | null>(ler(CHAVE_SESSAO));
  const mudoRef = useRef(mudo);
  const pararEscuta = useRef<(() => void) | null>(null);
  const iniciado = useRef(false);
  const temMicrofone = reconhecimentoDisponivel();
  const atalho = useRef<string | null>(comandoDoAtalho()); // ?comando=... na URL

  const guardarSessao = (id: string) => {
    sessao.current = id;
    gravar(CHAVE_SESSAO, id);
  };

  const adicionar = useCallback((autor: Mensagem["autor"], falas: Fala[], links: Link[] = [], ia = false) => {
    if (falas.length === 0 && links.length === 0) return;
    setMensagens((lista) => [...lista, { id: novoId(), autor, falas, links, hora: Date.now(), ia }]);
  }, []);

  const dizer = useCallback(async (falas: Fala[]) => {
    if (mudoRef.current) return;
    controleMaosLivres.current?.pausar(); // não ouvir a própria voz
    try {
      await falar(falas, () => !mudoRef.current);
    } finally {
      controleMaosLivres.current?.retomar();
    }
  }, []);

  const timers = usarTimers((timer) => {
    const falas = [{ texto: timer.mensagem, idioma: "pt" }];
    adicionar("luna", falas);
    notificar(timer.mensagem);
    void dizer(falas);
  });

  /** Se a resposta demorar, avisa que a Luna está acordando (servidor gratuito em repouso). */
  const avisandoDemora = useCallback(async <T,>(promessa: Promise<T>): Promise<T> => {
    const relogio = window.setTimeout(() => setAcordando(true), DEMORA_PARA_AVISO_MS);
    try {
      return await promessa;
    } finally {
      window.clearTimeout(relogio);
      setAcordando(false);
    }
  }, []);

  // ------------------------------------------------------------ conta
  const contar = useCallback((texto: string) => adicionar("luna", [{ texto, idioma: "pt" }]), [adicionar]);

  const concluirLogin = useCallback(
    async (nova: SessaoConta) => {
      setConta(nova);
      setContaAberta(false);
      try {
        const r = await entrarNaConta(sessao.current);
        atualizarEmail(r.email);
        setConta(contaGuardada());
        const trazidos = r.lembretes_trazidos
          ? ` Trouxe ${r.lembretes_trazidos} lembrete${r.lembretes_trazidos > 1 ? "s" : ""} para a sua conta.`
          : "";
        contar(`Pronto, você entrou como ${r.email}! ✨${trazidos}`);
        void reconfirmarAvisos(sessao.current);
      } catch (erro) {
        setAviso(erro instanceof ErroApi ? erro.message : "Não consegui concluir o login.");
      }
    },
    [contar],
  );

  async function sairDaConta() {
    await sair();
    setConta(null);
    setContaAberta(false);
    contar("Você saiu da conta. Seus lembretes continuam guardados nela 👋");
  }

  useEffect(() => quandoPerderConta(() => setConta(null)), []);

  /** Lembrete com hora: se ainda não há permissão, mostra o botão (o navegador só pergunta após um toque). */
  function oferecerAvisos() {
    const permissao = permissaoAvisos();
    if (permissao === "granted") void ligarAvisos(false);
    else if (permissao === "default") setConvidarAvisos(true);
    else if (permissao === "denied") {
      setAviso("As notificações estão bloqueadas para a Luna. Libere nas configurações do app/navegador para eu te avisar na hora.");
    } else {
      setAviso("Este navegador não recebe notificações com a Luna fechada. Deixe a Luna aberta ou use o app.");
    }
  }

  async function ligarAvisos(anunciar = true) {
    setConvidarAvisos(false);
    const resultado = await ativarAvisos(sessao.current);
    if (resultado === "ativado" && anunciar) contar("Notificações ativadas 🔔 Te aviso na hora, mesmo com a Luna fechada.");
    if (resultado === "negado") {
      setAviso("As notificações estão bloqueadas. Libere nas configurações para eu te avisar na hora.");
    } else if (resultado === "indisponivel") {
      setAviso("Este navegador não recebe notificações com a Luna fechada. Deixe a Luna aberta ou use o app.");
    }
  }

  // ------------------------------------------------------------ conexão
  const conectar = useCallback(async () => {
    setStatus("conectando");
    setAviso(null);
    try {
      const r = await avisandoDemora(iniciarSessao(sessao.current));
      guardarSessao(r.sessao_id);
      setStatus("online");
      if (loginPendente.current) {
        void concluirLogin(loginPendente.current);
        loginPendente.current = null;
      }
      // saúda só quando a conversa está vazia (reconectar não repete a saudação)
      setMensagens((lista) =>
        lista.length > 0 ? lista : [{ id: novoId(), autor: "luna", falas: r.falas, links: [], hora: Date.now() }],
      );
      listarHabilidades().then(setHabilidades).catch(() => setHabilidades([]));
      infoVoz()
        .then((v) => configurarVozNeural(v.ligada ? URL_API : null))
        .catch(() => configurarVozNeural(null));
    } catch {
      setStatus("offline");
    }
  }, [avisandoDemora, concluirLogin]);

  useEffect(() => {
    if (iniciado.current) return; // StrictMode monta duas vezes em dev
    iniciado.current = true;
    void conectar();
  }, [conectar]);

  // atalho do app: executa o comando assim que a Luna estiver online
  useEffect(() => {
    if (status !== "online" || !atalho.current) return;
    const comando = atalho.current;
    atalho.current = null;
    void enviar(comando, "texto");
  }, [status]); // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------ voz
  function ouvir(idioma = "pt-BR") {
    calar();
    setAviso(null);
    setParcial("");
    setOuvindo(true);
    let parar: (() => void) | null = null;
    parar = escutar({
      idioma,
      aoParcial: setParcial,
      aoFinal: (texto) => {
        setParcial("");
        if (texto) void enviar(texto, "voz");
      },
      aoTerminar: () => {
        // ignora o fim de uma escuta antiga se outra já começou (ex.: Luna perguntou algo)
        if (parar !== null && pararEscuta.current !== parar) return;
        setOuvindo(false);
        setParcial("");
        pararEscuta.current = null;
      },
      aoErro: setAviso,
    });
    pararEscuta.current = parar;
  }

  function alternarMaosLivres() {
    if (controleMaosLivres.current) {
      controleMaosLivres.current.parar();
      controleMaosLivres.current = null;
      setMaosLivres(null);
      setParcial("");
      return;
    }
    pararEscuta.current?.();
    calar();
    controleMaosLivres.current = ligarMaosLivres({
      aoComando: (texto) => void enviar(texto, "maos-livres"),
      aoEstado: setMaosLivres,
      aoParcial: setParcial,
      aoErro: (msg) => {
        setAviso(msg);
        controleMaosLivres.current = null;
        setMaosLivres(null);
      },
    });
    if (controleMaosLivres.current) {
      setMaosLivres("esperando");
      contar("Modo mãos livres ligado 🎧 É só dizer “Luna” antes do pedido. Ex.: “Luna, que horas são?”");
    }
  }

  useEffect(() => () => controleMaosLivres.current?.parar(), []);

  function alternarMicrofone() {
    if (controleMaosLivres.current) alternarMaosLivres(); // microfone normal e mãos livres não dividem o mic
    if (ouvindo) pararEscuta.current?.();
    else ouvir();
  }

  function alternarMudo() {
    const novo = !mudo;
    setMudo(novo);
    mudoRef.current = novo;
    gravar(CHAVE_MUDO, novo ? "1" : "0");
    if (novo) calar();
  }

  // ------------------------------------------------------------ comando
  async function enviar(frase: string, origem: Origem) {
    frase = frase.trim();
    if (!frase || pensando) return;
    adicionar("voce", [{ texto: frase, idioma: "pt" }]);
    setPensando(true);
    setAviso(null);
    try {
      // localização: só é PEDIDA em perguntas de clima; se já foi permitida, vai junto sempre
      const local = perguntaSobreClima(frase) ? await pedirLocalizacao() : localizacaoGuardada();
      const r = await avisandoDemora(
        enviarComandoAoVivo(frase, sessao.current, local, (texto) => setAoVivo(texto.replace(/[*_`#>]+/g, ""))),
      );
      setAoVivo("");
      guardarSessao(r.sessao_id);
      setStatus("online");
      const links = executarAcoes(r.acoes, {
        adicionarTimer: timers.adicionar,
        cancelarTimers: timers.cancelarTodos,
        encerrar: () => pararEscuta.current?.(),
        ativarAvisos: oferecerAvisos,
      });
      setPensando(false);
      adicionar("luna", r.falas, links, Boolean(r.via_ia) || r.habilidade === "ia.conversa");
      await dizer(r.falas);
      // se a Luna perguntou algo e a conversa era por voz, já abre o microfone
      if (r.aguardando_resposta && origem === "voz" && temMicrofone) ouvir(r.idioma_escuta ?? "pt-BR");
      if (r.aguardando_resposta && origem === "maos-livres") controleMaosLivres.current?.atentar();
    } catch (erro) {
      setPensando(false);
      setAoVivo("");
      if (erro instanceof ErroApi) {
        if (erro.status === undefined) setStatus("offline"); // sem resposta do servidor
        setAviso(erro.message);
      } else {
        console.error(erro);
        setAviso("Algo deu errado aqui no navegador. Tenta de novo?");
      }
    }
  }

  // ------------------------------------------------------------ tela
  const rotuloStatus = { conectando: "conectando…", online: "online", offline: "offline" }[status];

  return (
    <div className="app">
      <header className="topo">
        <div className="identidade">
          <div className="lua" aria-hidden="true" />
          <div>
            <h1>Luna</h1>
            <p className={`status status-${acordando ? "conectando" : status}`}>
              <span className="ponto" aria-hidden="true" />
              {acordando
                ? "acordando…"
                : ouvindo || maosLivres === "atenta"
                  ? "ouvindo…"
                  : pensando
                    ? "pensando…"
                    : maosLivres === "esperando"
                      ? "diga “Luna…”"
                      : rotuloStatus}
            </p>
          </div>
        </div>
        <div className="acoes-topo">
          {loginDisponivel() && (
            <button
              type="button"
              className={`icone${conta ? " logada" : ""}`}
              onClick={() => setContaAberta(true)}
              aria-label={conta ? `Conta: ${conta.email}` : "Entrar na conta"}
              title={conta ? conta.email : "Entrar"}
            >
              👤
            </button>
          )}
          {temMicrofone && (
            <button
              type="button"
              className={`icone${maosLivres ? " ligado" : ""}`}
              onClick={alternarMaosLivres}
              aria-pressed={maosLivres !== null}
              aria-label={maosLivres ? "Desligar modo mãos livres" : "Ligar modo mãos livres"}
              title="Mãos livres: diga “Luna” antes do pedido"
            >
              🎧
            </button>
          )}
          <button
            type="button"
            className="icone"
            onClick={alternarMudo}
            aria-pressed={mudo}
            aria-label={mudo ? "Ativar voz da Luna" : "Silenciar a Luna"}
            title={mudo ? "Ativar voz" : "Silenciar"}
          >
            {mudo ? "🔇" : "🔊"}
          </button>
          <button
            type="button"
            className="icone"
            onClick={() => setAjudaAberta(true)}
            aria-label="O que a Luna sabe fazer"
            title="Ajuda"
          >
            ?
          </button>
        </div>
      </header>

      {acordando && (
        <div className="aviso aviso-info" role="status">
          <span>
            😴 A Luna estava dormindo. O servidor gratuito desliga quando ninguém usa, e acordar leva até 50 segundos.
          </span>
        </div>
      )}
      {status === "offline" && (
        <div className="aviso aviso-erro" role="alert">
          <span>A Luna está offline. O servidor pode estar acordando.</span>
          <button type="button" onClick={() => void conectar()}>
            Tentar de novo
          </button>
        </div>
      )}
      {convidarAvisos && (
        <div className="aviso aviso-info" role="status">
          <span>🔔 Para eu te avisar na hora do lembrete, ative as notificações.</span>
          <button type="button" onClick={() => void ligarAvisos()}>
            Ativar notificações
          </button>
          <button type="button" onClick={() => setConvidarAvisos(false)} aria-label="Agora não">
            ×
          </button>
        </div>
      )}
      {aviso && status !== "offline" && (
        <div className="aviso" role="alert">
          <span>{aviso}</span>
          <button type="button" onClick={() => setAviso(null)} aria-label="Fechar aviso">
            ×
          </button>
        </div>
      )}

      <main className="conversa">
        <Mensagens mensagens={mensagens} pensando={pensando} parcial={parcial} aoVivo={aoVivo} />
      </main>

      <footer className="rodape">
        <Timers timers={timers.timers} aoCancelar={timers.cancelar} />
        {status === "online" && mensagens.length <= 1 && <Sugestoes aoEscolher={(f) => void enviar(f, "texto")} />}
        <Entrada
          desabilitado={status !== "online"}
          ouvindo={ouvindo}
          temMicrofone={temMicrofone}
          aoEnviar={(f) => void enviar(f, "texto")}
          aoMicrofone={alternarMicrofone}
        />
        {!temMicrofone && <p className="dica">Para falar com a Luna, use o Chrome ou o Edge.</p>}
      </footer>

      <Conta
        aberta={contaAberta}
        conta={conta}
        aoEntrar={(nova) => void concluirLogin(nova)}
        aoSair={() => void sairDaConta()}
        aoFechar={() => setContaAberta(false)}
      />
      <Ajuda
        aberta={ajudaAberta}
        habilidades={habilidades}
        aoEscolher={(f) => void enviar(f, "texto")}
        aoFechar={() => setAjudaAberta(false)}
      />
    </div>
  );
}
