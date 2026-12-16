"""
API HTTP da Luna (FastAPI).

    uvicorn luna.web.api:app --reload
    # documentação interativa em http://localhost:8000/docs

Variáveis de ambiente:
    LUNA_CORS_ORIGINS   origens liberadas, separadas por vírgula
                        (padrão: http://localhost:3000)
    LUNA_DB             caminho do SQLite dos lembretes
    LUNA_AVISOS_S       intervalo do disparo de lembretes vencidos (padrão 30; 0 desliga)
    SUPABASE_URL/SUPABASE_SECRET_KEY   banco e login (contas)
    VAPID_PRIVATE_KEY/VAPID_SUBJECT    notificações push (luna/push.py)
"""

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from .. import voz_neural
from ..armazenamento import ErroArmazenamento
from .contas import Conta, ContasIndisponiveis, TokenInvalido, VerificadorContas
from .servico import TAMANHO_MAXIMO_FRASE, FraseInvalida, PushIndisponivel, ServicoLuna

log = logging.getLogger("luna.api")


# ------------------------------------------------------------------ modelos
class SessaoEntrada(BaseModel):
    sessao_id: str | None = Field(default=None, max_length=64, description="ID salvo no navegador, se houver")


class Coordenadas(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class ComandoEntrada(BaseModel):
    frase: str = Field(min_length=1, max_length=TAMANHO_MAXIMO_FRASE, examples=["clima em Joinville"])
    sessao_id: str | None = Field(default=None, max_length=64)
    local: Coordenadas | None = Field(default=None, description="Localização do navegador (opcional), usada no clima")


class ChavesInscricao(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class InscricaoEntrada(BaseModel):
    """O PushSubscription.toJSON() do navegador, mais a sessão."""
    sessao_id: str | None = Field(default=None, max_length=64)
    endpoint: str = Field(min_length=10, max_length=1000)
    keys: ChavesInscricao


class CancelarInscricaoEntrada(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)


class ContaSaida(BaseModel):
    email: str
    sessao_id: str | None = None
    lembretes_trazidos: int = 0


class FalaSaida(BaseModel):
    texto: str
    idioma: str


class AcaoSaida(BaseModel):
    tipo: str = Field(examples=["abrir_url"])
    dados: dict = Field(examples=[{"url": "https://www.youtube.com/results?search_query=Queen"}])


class RespostaSaida(BaseModel):
    sessao_id: str
    nova_sessao: bool
    falas: list[FalaSaida]
    acoes: list[AcaoSaida]
    habilidade: str | None
    aguardando_resposta: bool
    idioma_escuta: str | None
    via_ia: bool = False


class HabilidadeSaida(BaseModel):
    nome: str
    descricao: str
    exemplo: str


# ---------------------------------------------------------------------- app
def _origens_cors() -> list[str]:
    valor = os.environ.get("LUNA_CORS_ORIGINS", "http://localhost:3000")
    return [o.strip() for o in valor.split(",") if o.strip()]


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


class SemHealthCheck(logging.Filter):
    """Tira do log de acesso as chamadas a /api/saude (o Render faz uma a cada poucos segundos)."""

    def filter(self, registro: logging.LogRecord) -> bool:
        return "/api/saude" not in registro.getMessage()


logging.getLogger("uvicorn.access").addFilter(SemHealthCheck())


async def _laco_de_avisos(servico: ServicoLuna, intervalo: float) -> None:
    """Dispara os lembretes vencidos a cada `intervalo` segundos (em thread: o envio é bloqueante)."""
    while True:
        try:
            await asyncio.to_thread(servico.disparar_avisos)
        except Exception:  # noqa: BLE001 - o laço nunca pode morrer
            log.exception("falha ao disparar avisos")
        await asyncio.sleep(intervalo)


def criar_app(servico: ServicoLuna | None = None, contas: VerificadorContas | None = None,
              intervalo_avisos: float | None = None) -> FastAPI:
    servico = servico or ServicoLuna()
    contas = contas or VerificadorContas()
    if intervalo_avisos is None:
        intervalo_avisos = float(os.environ.get("LUNA_AVISOS_S", "30"))

    @asynccontextmanager
    async def ciclo_de_vida(_app: FastAPI):
        tarefa = asyncio.create_task(_laco_de_avisos(servico, intervalo_avisos)) if intervalo_avisos > 0 else None
        yield
        if tarefa:
            tarefa.cancel()

    app = FastAPI(
        title="Luna API",
        version="1.1.0",
        description="Assistente virtual Luna: envie uma frase e receba falas e ações para o cliente executar.",
        lifespan=ciclo_de_vida,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origens_cors(),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @app.exception_handler(ErroArmazenamento)
    def banco_fora(_requisicao, erro: ErroArmazenamento) -> JSONResponse:
        log.error("armazenamento: %s", erro)
        return JSONResponse(status_code=503, content={"detail": "banco indisponível, tente de novo"})

    def conta_opcional(authorization: str | None = Header(default=None)) -> Conta | None:
        """Sem header: anônimo. Header com token inválido/expirado: 401 (o front renova ou sai)."""
        if not authorization:
            return None
        token = authorization.removeprefix("Bearer ").strip()
        try:
            return contas.verificar(token)
        except TokenInvalido as erro:
            raise HTTPException(status_code=401, detail=str(erro)) from erro
        except ContasIndisponiveis as erro:
            raise HTTPException(status_code=503, detail=str(erro)) from erro

    def conta_obrigatoria(conta: Conta | None = Depends(conta_opcional)) -> Conta:
        if conta is None:
            raise HTTPException(status_code=401, detail="faça login")
        return conta

    def usuario(conta: Conta | None) -> str | None:
        return conta.usuario if conta else None

    @app.get("/", include_in_schema=False)
    def raiz() -> RedirectResponse:
        return RedirectResponse(url="/docs")

    @app.get("/api/saude", tags=["infra"])
    def saude() -> dict:
        return {"status": "ok"}

    @app.post("/api/sessoes", response_model=RespostaSaida, tags=["luna"])
    def iniciar_sessao(entrada: SessaoEntrada | None = None,
                       conta: Conta | None = Depends(conta_opcional)) -> dict:
        """Cria ou retoma uma sessão e devolve a saudação."""
        return servico.iniciar(entrada.sessao_id if entrada else None, usuario(conta))

    @app.post("/api/comando", response_model=RespostaSaida, tags=["luna"])
    def comando(entrada: ComandoEntrada, conta: Conta | None = Depends(conta_opcional)) -> dict:
        """Processa uma frase. Guarde o `sessao_id` devolvido e envie-o nas próximas chamadas.
        Com `Authorization: Bearer <token do Supabase>`, os lembretes ficam na conta."""
        try:
            local = (entrada.local.lat, entrada.local.lon) if entrada.local else None
            return servico.comando(entrada.frase, entrada.sessao_id, local, usuario(conta))
        except FraseInvalida as erro:
            raise HTTPException(status_code=422, detail=str(erro)) from erro

    @app.post("/api/comando/stream", tags=["luna"], response_class=StreamingResponse,
              responses={200: {"content": {"application/x-ndjson": {}}}})
    def comando_stream(entrada: ComandoEntrada, conta: Conta | None = Depends(conta_opcional)) -> StreamingResponse:
        """Como /api/comando, mas em NDJSON: linhas `{"tipo":"pedaco","texto":...}` enquanto a IA
        escreve e uma última `{"tipo":"resposta", ...}` (mesmo formato de /api/comando)."""
        try:
            local = (entrada.local.lat, entrada.local.lon) if entrada.local else None
            partes = servico.comando_em_partes(entrada.frase, entrada.sessao_id, local, usuario(conta))
        except FraseInvalida as erro:
            raise HTTPException(status_code=422, detail=str(erro)) from erro
        linhas = (json.dumps(p, ensure_ascii=False) + "\n" for p in partes)
        return StreamingResponse(linhas, media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # -------------------------------------------------------------- voz
    @app.get("/api/voz/info", tags=["voz"])
    def voz_info() -> dict:
        """Se a voz neural está ligada. Desligada, o front usa a voz do navegador."""
        return {"ligada": voz_neural.ligada(), "voz": voz_neural.voz_para("pt")}

    @app.get("/api/voz", tags=["voz"], response_class=Response,
             responses={200: {"content": {"audio/mpeg": {}}}, 503: {"description": "use a voz do navegador"}})
    async def voz(texto: str = Query(min_length=1, max_length=voz_neural.TAMANHO_MAXIMO),
                  idioma: str = Query(default="pt", max_length=5)) -> Response:
        """Fala da Luna em MP3 (voz neural). Respostas iguais vêm do cache."""
        if not voz_neural.ligada():
            raise HTTPException(status_code=503, detail="voz neural desligada")
        try:
            audio = await voz_neural.sintetizar(texto, idioma)
        except voz_neural.VozIndisponivel as erro:
            raise HTTPException(status_code=503, detail=str(erro)) from erro
        return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})

    # ------------------------------------------------------------ contas
    @app.get("/api/conta", response_model=ContaSaida, tags=["conta"])
    def minha_conta(conta: Conta = Depends(conta_obrigatoria)) -> dict:
        return {"email": conta.email}

    @app.post("/api/conta/entrar", response_model=ContaSaida, tags=["conta"])
    def entrar(entrada: SessaoEntrada | None = None, conta: Conta = Depends(conta_obrigatoria)) -> dict:
        """Chamar logo após o login: traz para a conta os lembretes feitos sem login nesta sessão."""
        dados = servico.entrar(entrada.sessao_id if entrada else None, conta.usuario)
        return {"email": conta.email, **dados}

    # -------------------------------------------------------------- push
    @app.get("/api/push/chave", tags=["notificações"])
    def chave_push() -> dict:
        """Chave pública VAPID (applicationServerKey). `null` = notificações desligadas no servidor."""
        return servico.chave_push()

    @app.post("/api/push/inscrever", tags=["notificações"])
    def inscrever_push(entrada: InscricaoEntrada, conta: Conta | None = Depends(conta_opcional)) -> dict:
        try:
            return servico.inscrever_push(entrada.sessao_id, entrada.endpoint, entrada.keys.p256dh,
                                          entrada.keys.auth, usuario(conta))
        except FraseInvalida as erro:
            raise HTTPException(status_code=422, detail=str(erro)) from erro
        except PushIndisponivel as erro:
            raise HTTPException(status_code=503, detail=str(erro)) from erro

    @app.post("/api/push/cancelar", tags=["notificações"])
    def cancelar_push(entrada: CancelarInscricaoEntrada) -> dict:
        return servico.cancelar_push(entrada.endpoint)

    @app.get("/api/habilidades", response_model=list[HabilidadeSaida], tags=["luna"])
    def habilidades() -> list[dict]:
        """O que a Luna sabe fazer na web, com um exemplo de frase para cada."""
        return servico.habilidades()

    return app


app = criar_app()
