"""
Repositórios de lembretes. O Supabase é simulado por um PostgREST falso em
memória, que interpreta os filtros (eq., order) e valida os headers.
"""

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import pytest
import requests

from luna.armazenamento import ErroArmazenamento, Inscricao, repositorio_inscricoes, repositorio_lembretes
from luna.armazenamento.sqlite import InscricoesSQLite, LembretesSQLite
from luna.armazenamento.supabase import InscricoesSupabase, LembretesSupabase
from luna.core.relogio import fuso

URL = "https://projeto.supabase.co"
CHAVE_NOVA = "sb_secret_abc123"
CHAVE_LEGADA = "eyJhbGciOiJIUzI1NiJ9.legada.assinatura"


class RespostaFalsa:
    def __init__(self, status: int, corpo=None):
        self.status_code = status
        self._corpo = corpo
        self.text = json.dumps(corpo) if corpo is not None else ""

    def json(self):
        return self._corpo


class PostgRESTFalso:
    """Imita o suficiente do PostgREST do Supabase para os testes (várias tabelas)."""

    CHAVES = {"lembretes": "id", "inscricoes_push": "endpoint"}

    def __init__(self, chave_valida: str):
        self.chave_valida = chave_valida
        self.tabelas: dict[str, list[dict]] = {t: [] for t in self.CHAVES}
        self.proximo_id = 1
        self.chamadas: list[dict] = []
        self.fora_do_ar = False

    @property
    def linhas(self) -> list[dict]:
        return self.tabelas["lembretes"]

    def __call__(self, metodo, url, params=None, json=None, headers=None, timeout=None):
        self.chamadas.append({"metodo": metodo, "url": url, "params": params, "json": json, "headers": headers})
        if self.fora_do_ar:
            raise requests.ConnectionError("sem rede")
        assert url.startswith(f"{URL}/rest/v1/")
        tabela = url.rsplit("/", 1)[1]
        assert tabela in self.tabelas, tabela
        assert timeout, "toda chamada precisa de timeout"
        if headers.get("apikey") != self.chave_valida:
            return RespostaFalsa(401, {"message": "Invalid API key"})
        auth = headers.get("Authorization")
        if auth and not auth.removeprefix("Bearer ").startswith("eyJ") and auth != f"Bearer {headers['apikey']}":
            return RespostaFalsa(401, {"message": "Invalid JWT"})

        params = dict(params or {})
        controle = {k: params.pop(k) for k in ("select", "order", "limit", "on_conflict") if k in params}
        linhas = self.tabelas[tabela]

        def casa(linha):
            for campo, filtro in params.items():
                op, _, valor = filtro.partition(".")
                atual = linha.get(campo)
                if op == "eq" and str(atual) != unquote(valor):
                    return False
                if op == "is" and atual is not {"true": True, "false": False, "null": None}[valor]:
                    return False
                if op == "lte" and (atual is None or _iso(atual) > _iso(valor)):
                    return False
            return True

        if metodo == "POST":
            if tabela == "lembretes":
                linhas.append({"id": self.proximo_id, "quando": None, "avisado": False, **json,
                               "criado_em": "2026-11-24T23:48:10.123456+00:00"})  # 20:48 em Brasília
                self.proximo_id += 1
            else:
                chave = self.CHAVES[tabela]
                assert controle.get("on_conflict") == chave and "merge-duplicates" in headers.get("Prefer", "")
                self.tabelas[tabela] = [l for l in linhas if l[chave] != json[chave]] + [dict(json)]
            return RespostaFalsa(201)
        if metodo == "GET":
            campos = controle["select"].split(",")
            achadas = [l for l in linhas if casa(l)]
            if "order" in controle:
                campo = controle["order"].split(".")[0]
                achadas.sort(key=lambda l: (str(l[campo]) if campo == "quando" else l[campo]))
            return RespostaFalsa(200, [{c: l.get(c) for c in campos} for l in achadas])
        if metodo in ("DELETE", "PATCH"):
            assert params, f"{metodo} sem filtro mexeria na tabela inteira"
            alvo = [l for l in linhas if casa(l)]
            if metodo == "DELETE":
                self.tabelas[tabela] = [l for l in linhas if not casa(l)]
            else:
                for l in alvo:
                    l.update(json)
            return RespostaFalsa(200 if metodo == "PATCH" else 204, alvo if metodo == "PATCH" else None)
        raise AssertionError(metodo)


def _iso(valor) -> datetime:
    return datetime.fromisoformat(str(valor).replace("Z", "+00:00"))


@pytest.fixture
def supabase(monkeypatch):
    falso = PostgRESTFalso(CHAVE_NOVA)
    monkeypatch.setattr("requests.request", falso)
    monkeypatch.setenv("SUPABASE_URL", URL + "/")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", CHAVE_NOVA)
    return falso


# ----------------------------------------------------------------- escolha
def test_sem_variaveis_usa_sqlite(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SECRET_KEY", raising=False)
    assert isinstance(repositorio_lembretes(), LembretesSQLite)


def test_com_variaveis_usa_supabase(supabase):
    assert isinstance(repositorio_lembretes(), LembretesSupabase)


def test_so_a_url_nao_basta(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", URL)
    monkeypatch.delenv("SUPABASE_SECRET_KEY", raising=False)
    assert isinstance(repositorio_lembretes(), LembretesSQLite)


# ----------------------------------------------------------------- headers
def test_chave_nova_vai_so_no_apikey():
    repo = LembretesSupabase(URL, CHAVE_NOVA)
    assert repo.headers["apikey"] == CHAVE_NOVA and "Authorization" not in repo.headers


def test_chave_legada_vai_tambem_no_bearer():
    repo = LembretesSupabase(URL, CHAVE_LEGADA)
    assert repo.headers["Authorization"] == f"Bearer {CHAVE_LEGADA}"


# ------------------------------------------------- contrato (os dois bancos)
@pytest.fixture(params=["sqlite", "supabase"])
def repo(request, tmp_path, monkeypatch):
    if request.param == "sqlite":
        return LembretesSQLite(str(tmp_path / "x.db"))
    monkeypatch.setattr("requests.request", PostgRESTFalso(CHAVE_NOVA))
    return LembretesSupabase(URL, CHAVE_NOVA)


def test_contrato_do_repositorio(repo):
    repo.adicionar("ana", "comprar pão")
    repo.adicionar("bia", "segredo da bia")
    repo.adicionar("ana", "estudar regex")

    lista = repo.listar("ana")
    assert [l.texto for l in lista] == ["comprar pão", "estudar regex"]

    repo.remover("bia", lista[0].id)  # bia não apaga lembrete da ana
    assert len(repo.listar("ana")) == 2

    repo.remover("ana", lista[0].id)
    assert [l.texto for l in repo.listar("ana")] == ["estudar regex"]

    repo.limpar("ana")
    assert repo.listar("ana") == []
    assert [l.texto for l in repo.listar("bia")] == ["segredo da bia"]


# ------------------------------------------------------------- específicos
def test_data_vem_no_fuso_de_brasilia(supabase):
    repo = LembretesSupabase(URL, CHAVE_NOVA)
    repo.adicionar("ana", "x")
    assert repo.listar("ana")[0].criado_em == "24/11 20:48"


def test_usuario_com_caracteres_especiais_nao_vaza_filtro(supabase):
    repo = LembretesSupabase(URL, CHAVE_NOVA)
    repo.adicionar("ana", "da ana")
    assert repo.listar("ana&usuario=neq.x") == []


@pytest.mark.parametrize("problema", ["chave_errada", "fora_do_ar"])
def test_falhas_viram_erro_de_armazenamento(supabase, problema):
    if problema == "chave_errada":
        repo = LembretesSupabase(URL, "sb_secret_errada")
    else:
        supabase.fora_do_ar = True
        repo = LembretesSupabase(URL, CHAVE_NOVA)
    with pytest.raises(ErroArmazenamento):
        repo.listar("ana")


# ------------------------------------------------- pela Luna, de ponta a ponta
def test_luna_usa_o_supabase_quando_configurado(luna, sessao, supabase):
    luna.processar("lembrar de pagar a internet", sessao)
    r = luna.processar("ver lembretes", sessao)
    assert "pagar a internet" in r.texto and "24/11 20:48" in r.texto
    assert supabase.linhas[0]["usuario"] == sessao.id
    assert all("Authorization" not in c["headers"] for c in supabase.chamadas)


def test_luna_avisa_quando_o_banco_falha(luna, sessao, supabase, caplog):
    supabase.fora_do_ar = True
    r = luna.processar("ver lembretes", sessao)
    assert "Supabase inacessível" in caplog.text  # o motivo vai para o log do servidor
    assert r.habilidade == "lembretes.listar"
    assert len(r.falas) == 1 and "lembrete" in r.texto.lower()


def test_pergunta_pendente_salva_no_supabase(luna, sessao, supabase):
    luna.processar("criar lembrete", sessao)
    luna.processar("revisar o PR", sessao)
    assert [l["texto"] for l in supabase.linhas] == ["revisar o PR"]


def test_relogio_iso_com_z(supabase):
    repo = LembretesSupabase(URL, CHAVE_NOVA)
    assert repo._data("2026-01-01T12:00:00Z").strftime("%d/%m %H:%M") == "01/01 09:00"
    assert repo._data(datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat()).strftime("%d/%m %H:%M") == "31/12 21:00"


# ----------------------------------------------------- hora marcada e push
def test_contrato_de_lembretes_com_hora(repo):
    base = datetime(2026, 12, 15, 20, 0, tzinfo=fuso())
    repo.adicionar("ana", "pagar boleto", base + timedelta(hours=1))
    repo.adicionar("ana", "só anotação")
    repo.adicionar("bia", "ligar", base + timedelta(minutes=5))
    lista = repo.listar("ana")
    assert lista[0].momento == base + timedelta(hours=1) and lista[0].momento.utcoffset() == timedelta(hours=-3)
    assert lista[1].momento is None and not lista[0].avisado

    assert repo.vencidos(base) == []
    vencidos = repo.vencidos(base + timedelta(minutes=10))
    assert [(v.usuario, v.texto) for v in vencidos] == [("bia", "ligar")]
    assert [v.texto for v in repo.vencidos(base + timedelta(days=1))] == ["ligar", "pagar boleto"]

    repo.marcar_avisado(vencidos[0].id)
    assert [v.texto for v in repo.vencidos(base + timedelta(days=1))] == ["pagar boleto"]
    assert repo.listar("bia")[0].avisado


def test_mover_lembretes_entre_usuarios(repo):
    repo.adicionar("anonimo", "a")
    repo.adicionar("anonimo", "b")
    repo.adicionar("outro", "c")
    assert repo.mover("anonimo", "conta-ana") == 2
    assert [l.texto for l in repo.listar("conta-ana")] == ["a", "b"]
    assert repo.listar("anonimo") == []


@pytest.fixture(params=["sqlite", "supabase"])
def inscricoes(request, tmp_path, monkeypatch):
    if request.param == "sqlite":
        return InscricoesSQLite(str(tmp_path / "x.db"))
    monkeypatch.setattr("requests.request", PostgRESTFalso(CHAVE_NOVA))
    return InscricoesSupabase(URL, CHAVE_NOVA)


def test_contrato_de_inscricoes(inscricoes):
    a = Inscricao("https://fcm.googleapis.com/fcm/send/abc?x=1&y=2", "chave1", "auth1", "ana")
    inscricoes.salvar(a)
    inscricoes.salvar(Inscricao("https://fcm.googleapis.com/fcm/send/xyz", "k", "a", "bia"))
    inscricoes.salvar(Inscricao(a.endpoint, "chave2", "auth2", "ana"))  # mesmo aparelho: atualiza
    assert inscricoes.listar("ana") == [Inscricao(a.endpoint, "chave2", "auth2", "ana")]
    assert inscricoes.mover("ana", "conta") == 1 and inscricoes.listar("conta")[0].usuario == "conta"
    inscricoes.remover(a.endpoint)
    assert inscricoes.listar("conta") == [] and len(inscricoes.listar("bia")) == 1


def test_escolha_do_repositorio_de_inscricoes(supabase, monkeypatch):
    assert isinstance(repositorio_inscricoes(), InscricoesSupabase)
    monkeypatch.delenv("SUPABASE_URL")
    assert isinstance(repositorio_inscricoes(), InscricoesSQLite)


def test_banco_sem_migracao_continua_funcionando(supabase):
    """Antes de rodar o SQL novo: lembretes seguem funcionando (sem hora) e o disparo não quebra."""
    original = supabase.__call__

    def antigo(metodo, url, params=None, json=None, headers=None, timeout=None):
        usa_coluna_nova = "quando" in (json or {}) or "quando" in str(params or {}) or "avisado" in str(params or {})
        if url.endswith("/lembretes") and usa_coluna_nova:
            return RespostaFalsa(400, {"code": "42703", "message": 'column lembretes.quando does not exist'})
        return original(metodo, url, params=params, json=json, headers=headers, timeout=timeout)

    import requests as _r
    _r.request = antigo
    repo = LembretesSupabase(URL, CHAVE_NOVA)
    repo.adicionar("ana", "pagar boleto", datetime(2026, 12, 16, 9, tzinfo=fuso()))
    assert [(l.texto, l.momento) for l in repo.listar("ana")] == [("pagar boleto", None)]
    assert repo.vencidos(datetime(2030, 1, 1, tzinfo=fuso())) == []
