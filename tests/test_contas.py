"""Verificador de login (sem FastAPI: roda em qualquer ambiente)."""

import pytest
import requests

from luna.core.sessao import Sessao
from luna.web.contas import ContasIndisponiveis, TokenInvalido, VerificadorContas
from luna.web.servico import ServicoLuna


class Resp:
    def __init__(self, status, corpo=None):
        self.status_code, self._c = status, corpo or {}

    def json(self):
        return self._c


def test_desligado_sem_configuracao():
    with pytest.raises(ContasIndisponiveis):
        VerificadorContas("", "").verificar("x")


def test_cache_e_expiracao(monkeypatch):
    chamadas = []
    monkeypatch.setattr("requests.get", lambda *a, **k: chamadas.append(1) or Resp(200, {"id": "abc", "email": "a@b.c"}))
    tempo = [0.0]
    v = VerificadorContas("https://p.supabase.co", "sb_secret_x", ttl=60, relogio=lambda: tempo[0])
    assert v.verificar("t").usuario == "u:abc"
    v.verificar("t")
    assert len(chamadas) == 1
    tempo[0] = 61
    v.verificar("t")
    assert len(chamadas) == 2


@pytest.mark.parametrize("resposta, erro", [
    (Resp(401), TokenInvalido), (Resp(403), TokenInvalido), (Resp(500), ContasIndisponiveis),
    (Resp(200, {}), TokenInvalido), (requests.ConnectionError("x"), ContasIndisponiveis),
])
def test_erros(monkeypatch, resposta, erro):
    def get(*a, **k):
        if isinstance(resposta, Exception):
            raise resposta
        return resposta
    monkeypatch.setattr("requests.get", get)
    with pytest.raises(erro):
        VerificadorContas("https://p.supabase.co", "k").verificar("token")


def test_token_gigante_nem_vai_ao_supabase():
    with pytest.raises(TokenInvalido):
        VerificadorContas("https://p.supabase.co", "k").verificar("x" * 5000)


def test_sessao_logada_usa_a_conta():
    assert Sessao("abc").usuario == "abc"
    assert Sessao("abc", conta="u:1").usuario == "u:1"


def test_servico_entrar_move_e_logout_volta_a_anonimo():
    s = ServicoLuna()
    sid = s.iniciar()["sessao_id"]
    s.comando("lembrar de estudar", sid)
    assert s.entrar(sid, "u:ana")["lembretes_trazidos"] == 1
    assert "estudar" in str(s.comando("ver lembretes", sid, conta="u:ana")["falas"])
    assert "estudar" not in str(s.comando("ver lembretes", sid)["falas"])  # sem token: anônimo
