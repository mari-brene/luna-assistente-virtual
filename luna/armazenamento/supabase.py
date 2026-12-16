"""
Lembretes e inscrições de push no Supabase, via API REST (PostgREST), sem SDK.

Usa a chave *secret* do projeto (sb_secret_...), que só existe no backend.
Chaves novas vão APENAS no header `apikey`: mandá-las também em
`Authorization: Bearer` faz o Supabase rejeitar com "Invalid JWT".
A chave legada service_role (um JWT, começa com "eyJ") ainda é aceita e
vai nos dois headers.

As tabelas ficam com RLS ligado e sem policies: só o backend (chave secret)
consegue ler/gravar. Ver supabase/lembretes.sql.
"""

from datetime import datetime, timezone
from urllib.parse import quote

import requests

from ..core.relogio import fuso as fuso_por_nome
from .base import ErroArmazenamento, Inscricao, Lembrete, Vencido

TIMEOUT = 10


class _TabelaSupabase:
    tabela = ""

    def __init__(self, url: str, chave: str, fuso: str | None = None):
        self.endpoint = f"{url.rstrip('/')}/rest/v1/{self.tabela}"
        self.fuso = fuso_por_nome(fuso)
        self.headers = {"apikey": chave, "Content-Type": "application/json"}
        if chave.startswith("eyJ"):  # chave legada (JWT)
            self.headers["Authorization"] = f"Bearer {chave}"

    def _requisitar(self, metodo: str, params: dict | None = None, json=None,
                    prefer: str | None = None) -> requests.Response:
        headers = dict(self.headers)
        if prefer:
            headers["Prefer"] = prefer
        try:
            resposta = requests.request(
                metodo, self.endpoint, params=params, json=json, headers=headers, timeout=TIMEOUT
            )
        except requests.RequestException as erro:
            raise ErroArmazenamento(f"Supabase inacessível: {erro}") from erro
        if resposta.status_code >= 400:
            raise ErroArmazenamento(f"Supabase respondeu {resposta.status_code}: {resposta.text[:200]}")
        return resposta

    def _data(self, iso: str | None) -> datetime | None:
        if not iso:
            return None
        try:
            return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(self.fuso)
        except ValueError:
            return None

    def _mover(self, de: str, para: str) -> int:
        resposta = self._requisitar(
            "PATCH", params={"usuario": f"eq.{de}"}, json={"usuario": para}, prefer="return=representation"
        )
        return len(resposta.json())


class LembretesSupabase(_TabelaSupabase):
    tabela = "lembretes"

    def adicionar(self, usuario: str, texto: str, momento: datetime | None = None) -> None:
        dados = {"usuario": usuario, "texto": texto}
        if momento:
            dados["quando"] = momento.astimezone(timezone.utc).isoformat()
        self._requisitar("POST", json=dados, prefer="return=minimal")

    def listar(self, usuario: str) -> list[Lembrete]:
        resposta = self._requisitar(
            "GET",
            params={"select": "id,texto,criado_em,quando,avisado", "usuario": f"eq.{usuario}", "order": "id.asc"},
        )
        lembretes = []
        for l in resposta.json():
            criado = self._data(l["criado_em"])
            lembretes.append(Lembrete(
                l["id"], l["texto"], criado.strftime("%d/%m %H:%M") if criado else l["criado_em"],
                self._data(l.get("quando")), bool(l.get("avisado")),
            ))
        return lembretes

    def remover(self, usuario: str, lembrete_id: int) -> None:
        self._requisitar("DELETE", params={"id": f"eq.{lembrete_id}", "usuario": f"eq.{usuario}"})

    def limpar(self, usuario: str) -> None:
        self._requisitar("DELETE", params={"usuario": f"eq.{usuario}"})

    def vencidos(self, ate: datetime) -> list[Vencido]:
        resposta = self._requisitar("GET", params={
            "select": "id,usuario,texto", "avisado": "is.false",
            "quando": f"lte.{ate.astimezone(timezone.utc).isoformat()}", "order": "quando.asc", "limit": "100",
        })
        return [Vencido(l["id"], l["usuario"], l["texto"]) for l in resposta.json()]

    def marcar_avisado(self, lembrete_id: int) -> None:
        self._requisitar("PATCH", params={"id": f"eq.{lembrete_id}"}, json={"avisado": True},
                         prefer="return=minimal")

    def mover(self, de: str, para: str) -> int:
        return self._mover(de, para)


class InscricoesSupabase(_TabelaSupabase):
    tabela = "inscricoes_push"

    def salvar(self, inscricao: Inscricao) -> None:
        self._requisitar(
            "POST", params={"on_conflict": "endpoint"},
            json={"endpoint": inscricao.endpoint, "usuario": inscricao.usuario,
                  "p256dh": inscricao.p256dh, "auth": inscricao.auth},
            prefer="resolution=merge-duplicates,return=minimal",
        )

    def listar(self, usuario: str) -> list[Inscricao]:
        resposta = self._requisitar("GET", params={"select": "endpoint,p256dh,auth,usuario",
                                                   "usuario": f"eq.{usuario}"})
        return [Inscricao(l["endpoint"], l["p256dh"], l["auth"], l["usuario"]) for l in resposta.json()]

    def remover(self, endpoint: str) -> None:
        self._requisitar("DELETE", params={"endpoint": f"eq.{quote(endpoint, safe='')}"})

    def mover(self, de: str, para: str) -> int:
        return self._mover(de, para)
