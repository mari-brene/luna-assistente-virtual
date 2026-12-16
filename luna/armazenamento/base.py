"""Contratos dos repositórios: as habilidades e a API só conhecem estas interfaces."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class ErroArmazenamento(Exception):
    """Falha ao ler ou gravar (banco fora do ar, credencial errada...)."""


@dataclass(frozen=True)
class Lembrete:
    id: int
    texto: str
    criado_em: str  # já formatado para falar, ex.: "24/11 21:48"
    momento: datetime | None = None  # quando avisar (com fuso); None = só anotação
    avisado: bool = False


@dataclass(frozen=True)
class Vencido:
    id: int
    usuario: str
    texto: str


@dataclass(frozen=True)
class Inscricao:
    """Inscrição de Web Push de um navegador/app (PushSubscription)."""
    endpoint: str
    p256dh: str
    auth: str
    usuario: str = ""


class RepositorioLembretes(Protocol):
    def adicionar(self, usuario: str, texto: str, momento: datetime | None = None) -> None: ...

    def listar(self, usuario: str) -> list[Lembrete]: ...

    def remover(self, usuario: str, lembrete_id: int) -> None: ...

    def limpar(self, usuario: str) -> None: ...

    def vencidos(self, ate: datetime) -> list[Vencido]: ...

    def marcar_avisado(self, lembrete_id: int) -> None: ...

    def mover(self, de: str, para: str) -> int: ...


class RepositorioInscricoes(Protocol):
    def salvar(self, inscricao: Inscricao) -> None: ...

    def listar(self, usuario: str) -> list[Inscricao]: ...

    def remover(self, endpoint: str) -> None: ...

    def mover(self, de: str, para: str) -> int: ...
