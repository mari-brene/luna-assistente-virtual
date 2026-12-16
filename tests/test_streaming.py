"""Streaming das respostas da IA: leitura do SSE dos provedores, fila sem duplicar texto e o serviço."""

import json

import pytest
import requests

from luna.core.sessao import Sessao
from luna.ia import Conversa, criar_conversa
from luna.ia.gemini import ClienteGemini, ErroIA
from luna.ia.limites import LimitadorTaxa
from luna.ia.openai_compat import ClienteOpenAICompat


class StreamFalso:
    """Resposta HTTP em streaming: linhas SSE (opcionalmente quebrando no meio)."""

    def __init__(self, eventos, status=200, cair_depois=None):
        self.status_code = status
        self.linhas = [f"data: {json.dumps(e)}" if not isinstance(e, str) else e for e in eventos]
        self.cair_depois = cair_depois
        self.text = ""

    def iter_lines(self, decode_unicode=False):
        for i, linha in enumerate(self.linhas):
            if self.cair_depois is not None and i == self.cair_depois:
                raise requests.ConnectionError("caiu")
            yield linha
            yield ""

    def json(self):
        return {"error": {"message": "erro"}}

    def close(self):
        pass


def groq(monkeypatch, *respostas):
    chamadas = []
    fila = list(respostas)

    def post(url, json=None, headers=None, timeout=None, stream=False):
        chamadas.append({"url": url, "corpo": json, "stream": stream})
        return fila.pop(0)
    monkeypatch.setattr("requests.post", post)
    return chamadas


def delta(texto=None, tool=None):
    d = {}
    if texto:
        d["content"] = texto
    if tool:
        d["tool_calls"] = [tool]
    return {"choices": [{"delta": d}]}


def test_openai_compat_entrega_pedacos_e_monta_texto(monkeypatch):
    chamadas = groq(monkeypatch, StreamFalso([delta("Oi, "), delta("eu sou "), delta("a Luna!"), "data: [DONE]"]))
    pedacos = []
    r = ClienteOpenAICompat("k", "m", "https://api.groq.com/openai/v1", "groq").gerar(
        "inst", [("user", "oi")], ao_pedaco=pedacos.append)
    assert pedacos == ["Oi, ", "eu sou ", "a Luna!"] and r.texto == "Oi, eu sou a Luna!"
    assert chamadas[0]["corpo"]["stream"] is True and chamadas[0]["stream"] is True


def test_openai_compat_junta_argumentos_da_funcao(monkeypatch):
    groq(monkeypatch, StreamFalso([
        delta(tool={"index": 0, "function": {"name": "executar_comando", "arguments": '{"fra'}}),
        delta(tool={"index": 0, "function": {"arguments": 'se": "ver lembretes"}'}}),
    ]))
    r = ClienteOpenAICompat("k", "m", "https://x/v1", "groq").gerar("i", [("user", "x")], ao_pedaco=lambda t: None)
    assert r.chamada == ("executar_comando", {"frase": "ver lembretes"})


def test_gemini_stream_ignora_pensamentos(monkeypatch):
    def parte(**p):
        return {"candidates": [{"content": {"parts": [p]}}]}
    chamadas = groq(monkeypatch, StreamFalso([parte(text="hmm", thought=True), parte(text="Bora "), parte(text="lá!")]))
    pedacos = []
    r = ClienteGemini("k", "gemini-x").gerar("i", [("user", "x")], ao_pedaco=pedacos.append)
    assert pedacos == ["Bora ", "lá!"] and r.texto == "Bora lá!"
    assert ":streamGenerateContent?alt=sse" in chamadas[0]["url"]


def test_sem_callback_continua_sem_stream(monkeypatch):
    class Normal:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "inteiro"}}]}
    chamadas = groq(monkeypatch, Normal())
    assert ClienteOpenAICompat("k", "m", "https://x/v1", "groq").gerar("i", [("user", "x")]).texto == "inteiro"
    assert "stream" not in chamadas[0]["corpo"] and chamadas[0]["stream"] is False


def test_queda_no_meio_nao_passa_para_outro_provedor(monkeypatch):
    """Se já mostrou parte do texto, trocar de provedor repetiria a resposta do zero."""
    chamadas = groq(monkeypatch, StreamFalso([delta("Era uma "), delta("vez")], cair_depois=1),
                    StreamFalso([delta("OUTRO PROVEDOR")]))
    a = ClienteOpenAICompat("k", "m", "https://a/v1", "groq")
    b = ClienteOpenAICompat("k", "m", "https://b/v1", "mistral")
    conversa = Conversa([a, b], LimitadorTaxa())
    pedacos = []
    r = conversa.responder("conta uma história", Sessao("s" * 20), ao_pedaco=pedacos.append)
    assert pedacos == ["Era uma "] and len(chamadas) == 1
    assert r.texto is None and r.fala == "ia_sobrecarregada"


def test_erro_antes_do_primeiro_pedaco_ainda_passa_para_o_proximo(monkeypatch):
    chamadas = groq(monkeypatch, StreamFalso([], status=429), StreamFalso([delta("do Mistral")]))
    a = ClienteOpenAICompat("k", "m", "https://a/v1", "groq")
    b = ClienteOpenAICompat("k", "m", "https://b/v1", "mistral")
    pedacos = []
    r = Conversa([a, b], LimitadorTaxa()).responder("oi", Sessao("s" * 20), ao_pedaco=pedacos.append)
    assert r.texto == "do Mistral" and pedacos == ["do Mistral"] and len(chamadas) == 2


def test_servico_transmite_pedacos_e_resposta_final(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("LUNA_IA_ORDEM", "groq")
    groq(monkeypatch, StreamFalso([delta("Python "), delta("é demais 🐍")]))
    from luna.web.servico import ServicoLuna
    assert criar_conversa() is not None
    s = ServicoLuna()
    partes = list(s.comando_em_partes("qual sua linguagem favorita"))
    assert [p["tipo"] for p in partes] == ["pedaco", "pedaco", "resposta"]
    assert partes[-1]["falas"][0]["texto"] == "Python é demais 🐍" and partes[-1]["habilidade"] == "ia.conversa"
    # comandos diretos: só a resposta, sem pedaços
    assert [p["tipo"] for p in s.comando_em_partes("que horas são")] == ["resposta"]


def test_servico_valida_antes_de_transmitir():
    from luna.web.servico import FraseInvalida, ServicoLuna
    with pytest.raises(FraseInvalida):
        ServicoLuna().comando_em_partes("   ")


def test_falha_inesperada_vira_evento_de_erro(monkeypatch):
    from luna.web.servico import ServicoLuna
    s = ServicoLuna()
    monkeypatch.setattr(s.luna, "processar", lambda *a, **k: 1 / 0)
    assert list(s.comando_em_partes("oi"))[-1]["tipo"] == "erro"


def test_erro_do_provedor_nao_vira_pedaco(monkeypatch):
    groq(monkeypatch, StreamFalso([], status=401))
    with pytest.raises(ErroIA):
        ClienteOpenAICompat("k", "m", "https://x/v1", "groq").gerar("i", [("user", "x")], ao_pedaco=lambda t: None)
