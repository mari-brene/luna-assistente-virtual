"""Testes HTTP da API. Pulados se FastAPI/httpx não estiverem instalados (rodam na CI)."""

import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from luna.web.api import criar_app  # noqa: E402


@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setenv("LUNA_CORS_ORIGINS", "https://luna.exemplo.app")
    return TestClient(criar_app())


def test_raiz_redireciona_para_docs(cliente):
    r = cliente.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/docs"


def test_saude(cliente):
    assert cliente.get("/api/saude").json() == {"status": "ok"}


def test_fluxo_completo(cliente):
    inicio = cliente.post("/api/sessoes")
    assert inicio.status_code == 200
    sid = inicio.json()["sessao_id"]

    r = cliente.post("/api/comando", json={"frase": "criar lembrete", "sessao_id": sid})
    assert r.status_code == 200 and r.json()["aguardando_resposta"] is True

    cliente.post("/api/comando", json={"frase": "testar a API", "sessao_id": sid})
    falas = cliente.post("/api/comando", json={"frase": "ver lembretes", "sessao_id": sid}).json()["falas"]
    assert any("testar a API" in f["texto"] for f in falas)


def test_iniciar_sem_corpo_e_com_corpo(cliente):
    sid = cliente.post("/api/sessoes").json()["sessao_id"]
    r = cliente.post("/api/sessoes", json={"sessao_id": sid})
    assert r.json()["sessao_id"] == sid and r.json()["nova_sessao"] is False


def test_acao_no_formato_documentado(cliente):
    acoes = cliente.post("/api/comando", json={"frase": "tocar Queen"}).json()["acoes"]
    assert acoes == [{"tipo": "abrir_url", "dados": {"url": "https://www.youtube.com/results?search_query=Queen"}}]


@pytest.mark.parametrize("corpo", [{}, {"frase": ""}, {"frase": "a" * 501}, {"frase": "   "}, {"frase": "oi", "sessao_id": "x" * 65}])
def test_entrada_invalida_devolve_422(cliente, corpo):
    assert cliente.post("/api/comando", json=corpo).status_code == 422


def test_habilidades(cliente):
    lista = cliente.get("/api/habilidades").json()
    assert lista and {"nome", "descricao", "exemplo"} <= set(lista[0])


def test_cors_libera_so_a_origem_configurada(cliente):
    ok = cliente.options("/api/comando", headers={"Origin": "https://luna.exemplo.app", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "https://luna.exemplo.app"
    bloqueado = cliente.options("/api/comando", headers={"Origin": "https://malicioso.com", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bloqueado.headers


def test_docs_openapi(cliente):
    esquema = cliente.get("/openapi.json").json()
    assert "/api/comando" in esquema["paths"]


def test_health_check_nao_polui_o_log():
    import logging
    from luna.web.api import SemHealthCheck

    filtro = SemHealthCheck()
    def registro(msg):
        return logging.LogRecord("uvicorn.access", logging.INFO, "", 0, msg, None, None)
    assert not filtro.filter(registro('10.0.0.1:123 - "GET /api/saude HTTP/1.1" 200'))
    assert filtro.filter(registro('10.0.0.1:123 - "POST /api/comando HTTP/1.1" 200'))


def test_comando_aceita_localizacao(cliente):
    r = cliente.post("/api/comando", json={"frase": "que horas são", "local": {"lat": -26.3, "lon": -48.85}})
    assert r.status_code == 200


@pytest.mark.parametrize("local", [{"lat": 95, "lon": 0}, {"lat": 0}, {"lat": "x", "lon": 1}])
def test_localizacao_invalida_devolve_422(cliente, local):
    assert cliente.post("/api/comando", json={"frase": "clima", "local": local}).status_code == 422


# ------------------------------------------------------------ contas e push
class AuthFalso:
    """GET /auth/v1/user do Supabase: token 'bom' é da Ana; o resto é inválido."""

    def __init__(self):
        self.chamadas = 0

    def __call__(self, url, headers=None, timeout=None):
        self.chamadas += 1
        assert url.endswith("/auth/v1/user") and headers["apikey"] == "sb_secret_x" and timeout
        ok = headers["Authorization"] == "Bearer bom"
        corpo = {"id": "1111-ana", "email": "ana@exemplo.com"} if ok else {"msg": "invalid JWT"}
        return type("R", (), {"status_code": 200 if ok else 401, "json": lambda self: corpo})()


@pytest.fixture
def cliente_contas(monkeypatch):
    from luna.web.contas import VerificadorContas
    auth = AuthFalso()
    app = criar_app(contas=VerificadorContas("https://p.supabase.co", "sb_secret_x", http_get=auth),
                    intervalo_avisos=0)
    c = TestClient(app)
    c.supabase_auth = auth
    return c


def test_comando_anonimo_continua_funcionando(cliente_contas):
    assert cliente_contas.post("/api/comando", json={"frase": "que horas são"}).status_code == 200


def test_token_invalido_da_401(cliente_contas):
    r = cliente_contas.post("/api/comando", json={"frase": "oi"}, headers={"Authorization": "Bearer ruim"})
    assert r.status_code == 401
    assert cliente_contas.get("/api/conta").status_code == 401


def test_login_traz_lembretes_da_sessao_anonima(cliente_contas):
    bom = {"Authorization": "Bearer bom"}
    sid = cliente_contas.post("/api/sessoes").json()["sessao_id"]
    cliente_contas.post("/api/comando", json={"frase": "lembrar de comprar pão", "sessao_id": sid})

    r = cliente_contas.post("/api/conta/entrar", json={"sessao_id": sid}, headers=bom)
    assert r.json() == {"email": "ana@exemplo.com", "sessao_id": sid, "lembretes_trazidos": 1}
    assert cliente_contas.get("/api/conta", headers=bom).json()["email"] == "ana@exemplo.com"

    # em outro aparelho (outra sessão), logada: vê o mesmo lembrete
    outro = cliente_contas.post("/api/sessoes", headers=bom).json()["sessao_id"]
    falas = cliente_contas.post("/api/comando", json={"frase": "ver lembretes", "sessao_id": outro},
                                headers=bom).json()["falas"]
    assert any("comprar pão" in f["texto"] for f in falas)
    # sem login, a sessão anônima já não tem o lembrete
    falas = cliente_contas.post("/api/comando", json={"frase": "ver lembretes", "sessao_id": sid}).json()["falas"]
    assert not any("comprar pão" in f["texto"] for f in falas)
    assert cliente_contas.supabase_auth.chamadas == 1  # token verificado uma vez e guardado em cache


def test_push_desligado_sem_chave(cliente_contas, monkeypatch):
    monkeypatch.delenv("VAPID_PRIVATE_KEY", raising=False)
    assert cliente_contas.get("/api/push/chave").json() == {"chave": None}
    r = cliente_contas.post("/api/push/inscrever", json={
        "endpoint": "https://fcm.googleapis.com/fcm/send/x", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}})
    assert r.status_code == 503


def test_push_inscrever_e_cancelar(cliente_contas, monkeypatch):
    from luna import push
    from luna.armazenamento import repositorio_inscricoes
    monkeypatch.setenv("VAPID_PRIVATE_KEY", push.gerar_chave_privada())
    assert len(push.de_b64url(cliente_contas.get("/api/push/chave").json()["chave"])) == 65
    sid = cliente_contas.post("/api/sessoes").json()["sessao_id"]
    corpo = {"sessao_id": sid, "endpoint": "https://fcm.googleapis.com/fcm/send/x",
             "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}
    assert cliente_contas.post("/api/push/inscrever", json=corpo).json() == {"ok": True}
    assert repositorio_inscricoes().listar(sid)[0].endpoint == corpo["endpoint"]

    corpo["endpoint"] = "https://evil.com/x"
    assert cliente_contas.post("/api/push/inscrever", json=corpo).status_code == 422
    cliente_contas.post("/api/push/cancelar", json={"endpoint": "https://fcm.googleapis.com/fcm/send/x"})
    assert repositorio_inscricoes().listar(sid) == []


def test_cors_libera_authorization(monkeypatch):
    monkeypatch.setenv("LUNA_CORS_ORIGINS", "https://luna.exemplo.app")
    r = TestClient(criar_app(intervalo_avisos=0)).options("/api/comando", headers={
        "Origin": "https://luna.exemplo.app", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.status_code == 200 and "authorization" in r.headers["access-control-allow-headers"].lower()


def test_voz_neural_pela_api(monkeypatch):
    from luna import voz_neural

    async def motor(texto, voz):
        return b"ID3" + texto.encode()

    monkeypatch.setattr(voz_neural, "ligada", lambda: True)
    monkeypatch.setattr(voz_neural, "_edge", motor)
    c = TestClient(criar_app(intervalo_avisos=0))
    assert c.get("/api/voz/info").json()["ligada"] is True
    r = c.get("/api/voz", params={"texto": "Oi! 🌙", "idioma": "pt"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"ID3Oi!"
    assert c.get("/api/voz", params={"texto": "x" * 501}).status_code == 422

    monkeypatch.setattr(voz_neural, "ligada", lambda: False)
    assert c.get("/api/voz", params={"texto": "oi"}).status_code == 503


def test_comando_em_streaming_ndjson(cliente):
    r = cliente.post("/api/comando/stream", json={"frase": "que horas são"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    linhas = [json.loads(l) for l in r.text.splitlines() if l.strip()]
    assert linhas[-1]["tipo"] == "resposta" and linhas[-1]["habilidade"] == "tempo.hora"
    assert cliente.post("/api/comando/stream", json={"frase": " "}).status_code == 422
