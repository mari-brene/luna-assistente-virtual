"""
Contas (login) pelo Supabase Auth.

O front faz o login direto no Supabase (código/link por e-mail) e manda o token
de acesso em `Authorization: Bearer ...`. Aqui a API pergunta ao próprio
Supabase de quem é o token (GET /auth/v1/user): sem segredo de JWT para
guardar, e um token revogado (logout) deixa de valer na hora. O resultado fica
em cache por alguns minutos para não consultar a cada frase.

Usa as mesmas variáveis do armazenamento: SUPABASE_URL e SUPABASE_SECRET_KEY.
"""

import os
import threading
import time
from dataclasses import dataclass

import requests

TIMEOUT = 8
TAMANHO_MAXIMO_TOKEN = 4096


class TokenInvalido(Exception):
    """Token ausente do Supabase, expirado ou revogado: o front deve renovar ou pedir login."""


class ContasIndisponiveis(Exception):
    """Login não configurado ou Supabase fora do ar."""


@dataclass(frozen=True)
class Conta:
    id: str
    email: str

    @property
    def usuario(self) -> str:
        return f"u:{self.id}"  # prefixo: nunca colide com IDs de sessão anônima


class VerificadorContas:
    def __init__(self, url: str | None = None, chave: str | None = None, ttl: float = 300,
                 relogio=time.monotonic, http_get=None):
        self.url = (url if url is not None else os.environ.get("SUPABASE_URL", "")).strip().rstrip("/")
        self.chave = (chave if chave is not None else os.environ.get("SUPABASE_SECRET_KEY", "")).strip()
        self.ttl = ttl
        self.relogio = relogio
        self._get = http_get or requests.get  # injetável nos testes (sem mexer no requests global)
        self._cache: dict[str, tuple[Conta, float]] = {}
        self._trava = threading.Lock()

    @property
    def ativo(self) -> bool:
        return bool(self.url and self.chave)

    def verificar(self, token: str) -> Conta:
        if not self.ativo:
            raise ContasIndisponiveis("login não configurado no servidor")
        if not token or len(token) > TAMANHO_MAXIMO_TOKEN:
            raise TokenInvalido("token inválido")
        agora = self.relogio()
        with self._trava:
            guardado = self._cache.get(token)
            if guardado and guardado[1] > agora:
                return guardado[0]
        try:
            resposta = self._get(
                f"{self.url}/auth/v1/user", timeout=TIMEOUT,
                headers={"apikey": self.chave, "Authorization": f"Bearer {token}"},
            )
        except requests.RequestException as erro:
            raise ContasIndisponiveis(f"Supabase Auth inacessível: {erro}") from erro
        if resposta.status_code in (401, 403):
            raise TokenInvalido("sessão expirada")
        if resposta.status_code >= 400:
            raise ContasIndisponiveis(f"Supabase Auth respondeu {resposta.status_code}")
        dados = resposta.json()
        if not dados.get("id"):
            raise TokenInvalido("token sem usuário")
        conta = Conta(dados["id"], dados.get("email") or "")
        with self._trava:
            if len(self._cache) > 5000:
                self._cache = {t: v for t, v in self._cache.items() if v[1] > agora}
            self._cache[token] = (conta, agora + self.ttl)
        return conta

    def esquecer(self, token: str) -> None:
        with self._trava:
            self._cache.pop(token, None)
