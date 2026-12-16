// Login pelo Supabase Auth, direto da API REST (sem SDK): código ou link por e-mail.
//
// Configuração (Vercel): VITE_SUPABASE_URL e VITE_SUPABASE_PUBLISHABLE_KEY (chave pública).
// Sem elas, o login fica escondido e a Luna funciona como antes (anônima).

const URL_SUPABASE = (import.meta.env.VITE_SUPABASE_URL ?? "").replace(/\/+$/, "");
const CHAVE_PUBLICA = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY ?? "";
const CHAVE = "luna:conta";
const MARGEM_MS = 60_000; // renova o token um minuto antes de expirar

export interface SessaoConta {
  token: string;
  renovacao: string;
  expira: number; // epoch ms
  email: string;
}

export const loginDisponivel = (): boolean => Boolean(URL_SUPABASE && CHAVE_PUBLICA);

export function contaGuardada(): SessaoConta | null {
  try {
    const dados = JSON.parse(localStorage.getItem(CHAVE) ?? "null");
    return dados?.token && dados?.renovacao ? (dados as SessaoConta) : null;
  } catch {
    return null;
  }
}

function guardar(conta: SessaoConta | null): void {
  try {
    if (conta) localStorage.setItem(CHAVE, JSON.stringify(conta));
    else localStorage.removeItem(CHAVE);
  } catch {
    /* modo privado: fica só na memória desta aba */
  }
}

async function auth(caminho: string, corpo: object, token?: string): Promise<Record<string, unknown>> {
  const resposta = await fetch(`${URL_SUPABASE}/auth/v1/${caminho}`, {
    method: "POST",
    headers: {
      apikey: CHAVE_PUBLICA,
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(corpo),
  });
  const dados = await resposta.json().catch(() => ({}));
  if (!resposta.ok) {
    const msg = String(dados.msg ?? dados.error_description ?? dados.message ?? "");
    if (resposta.status === 429 || /rate limit/i.test(msg)) throw new Error("Muitas tentativas. Espera alguns minutos.");
    if (/expired|invalid/i.test(msg)) throw new Error("Código inválido ou expirado.");
    throw new Error("Não consegui falar com o servidor de login.");
  }
  return dados;
}

function deTokens(dados: Record<string, unknown>, emailPadrao = ""): SessaoConta {
  const usuario = (dados.user ?? {}) as { email?: string };
  return {
    token: String(dados.access_token),
    renovacao: String(dados.refresh_token),
    expira: Date.now() + Number(dados.expires_in ?? 3600) * 1000,
    email: usuario.email ?? emailPadrao,
  };
}

/** Manda o e-mail com o código (e o link mágico, que volta para este mesmo site). */
export async function pedirCodigo(email: string): Promise<void> {
  const volta = encodeURIComponent(window.location.origin + "/");
  await auth(`otp?redirect_to=${volta}`, { email, create_user: true });
}

export async function confirmarCodigo(email: string, codigo: string): Promise<SessaoConta> {
  const conta = deTokens(await auth("verify", { type: "email", email, token: codigo.trim() }), email);
  guardar(conta);
  return conta;
}

/** Login pelo link do e-mail: o Supabase volta com os tokens no #fragmento da URL. */
export function contaDoLink(): SessaoConta | null {
  const hash = new URLSearchParams(window.location.hash.slice(1));
  const token = hash.get("access_token");
  const renovacao = hash.get("refresh_token");
  if (!token || !renovacao) return null;
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  let email = "";
  try {
    email = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).email ?? "";
  } catch {
    /* sem e-mail no token: a API devolve depois */
  }
  const conta = { token, renovacao, expira: Date.now() + Number(hash.get("expires_in") ?? 3600) * 1000, email };
  guardar(conta);
  return conta;
}

let renovando: Promise<SessaoConta | null> | null = null;

/** Token válido para mandar à API (renova se estiver perto de expirar). null = anônimo. */
export async function tokenAtual(forcarRenovacao = false): Promise<string | null> {
  const conta = contaGuardada();
  if (!conta) return null;
  if (!forcarRenovacao && conta.expira - Date.now() > MARGEM_MS) return conta.token;
  renovando ??= auth("token?grant_type=refresh_token", { refresh_token: conta.renovacao })
    .then((dados) => {
      const nova = deTokens(dados, conta.email);
      guardar(nova);
      return nova;
    })
    .catch(() => {
      guardar(null); // renovação recusada: volta a ser anônimo
      return null;
    })
    .finally(() => {
      renovando = null;
    });
  return (await renovando)?.token ?? null;
}

export function atualizarEmail(email: string): void {
  const conta = contaGuardada();
  if (conta && email && conta.email !== email) guardar({ ...conta, email });
}

export async function sair(): Promise<void> {
  const conta = contaGuardada();
  guardar(null);
  if (conta) await auth("logout", {}, conta.token).catch(() => undefined);
}
