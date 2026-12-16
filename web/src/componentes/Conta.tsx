import { type FormEvent, useEffect, useRef, useState } from "react";
import { confirmarCodigo, pedirCodigo, type SessaoConta } from "../conta";

interface Props {
  aberta: boolean;
  conta: SessaoConta | null;
  aoEntrar: (conta: SessaoConta) => void;
  aoSair: () => void;
  aoFechar: () => void;
}

export function Conta({ aberta, conta, aoEntrar, aoSair, aoFechar }: Props) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [email, setEmail] = useState("");
  const [codigo, setCodigo] = useState("");
  const [etapa, setEtapa] = useState<"email" | "codigo">("email");
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    const d = dialogo.current;
    if (!d) return;
    if (aberta && !d.open) d.showModal();
    if (!aberta && d.open) d.close();
    if (!aberta) {
      setErro(null);
      setCodigo("");
    }
  }, [aberta]);

  async function enviarEmail(e: FormEvent) {
    e.preventDefault();
    setOcupado(true);
    setErro(null);
    try {
      await pedirCodigo(email.trim());
      setEtapa("codigo");
    } catch (falha) {
      setErro((falha as Error).message);
    } finally {
      setOcupado(false);
    }
  }

  async function enviarCodigo(e: FormEvent) {
    e.preventDefault();
    setOcupado(true);
    setErro(null);
    try {
      aoEntrar(await confirmarCodigo(email.trim(), codigo));
      setEtapa("email");
      setCodigo("");
    } catch (falha) {
      setErro((falha as Error).message);
    } finally {
      setOcupado(false);
    }
  }

  return (
    <dialog
      ref={dialogo}
      className="conta"
      onClose={aoFechar}
      onClick={(e) => e.target === dialogo.current && aoFechar()}
      aria-labelledby="conta-titulo"
    >
      <header>
        <h2 id="conta-titulo">{conta ? "Sua conta" : "Entrar"}</h2>
        <button type="button" onClick={aoFechar} aria-label="Fechar">
          ×
        </button>
      </header>
      {conta ? (
        <div className="conta-corpo">
          <p>
            Conectada como <strong>{conta.email || "você"}</strong>. Seus lembretes aparecem em todos os aparelhos onde
            você entrar.
          </p>
          <button type="button" className="botao-secundario" onClick={aoSair}>
            Sair
          </button>
        </div>
      ) : etapa === "email" ? (
        <form className="conta-corpo" onSubmit={enviarEmail}>
          <p>Entre para guardar seus lembretes na nuvem e usar a Luna no celular e no computador.</p>
          <label htmlFor="conta-email">E-mail</label>
          <input
            id="conta-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="voce@exemplo.com"
          />
          <button type="submit" className="botao-principal" disabled={ocupado}>
            {ocupado ? "Enviando…" : "Receber código"}
          </button>
        </form>
      ) : (
        <form className="conta-corpo" onSubmit={enviarCodigo}>
          <p>
            Mandei um e-mail para <strong>{email}</strong>. Digite o código ou toque no link do e-mail.
          </p>
          <label htmlFor="conta-codigo">Código</label>
          <input
            id="conta-codigo"
            inputMode="numeric"
            autoComplete="one-time-code"
            required
            pattern="[0-9]{6,10}"
            value={codigo}
            onChange={(e) => setCodigo(e.target.value.replace(/\D/g, ""))}
            placeholder="123456"
          />
          <button type="submit" className="botao-principal" disabled={ocupado}>
            {ocupado ? "Conferindo…" : "Entrar"}
          </button>
          <button type="button" className="botao-link" onClick={() => setEtapa("email")}>
            Usar outro e-mail
          </button>
        </form>
      )}
      {erro && (
        <p className="conta-erro" role="alert">
          {erro}
        </p>
      )}
    </dialog>
  );
}
