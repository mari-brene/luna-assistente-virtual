"""
Onde os dados ficam guardados, escolhido por variável de ambiente:

    SUPABASE_URL + SUPABASE_SECRET_KEY definidas  ->  Supabase (produção)
    caso contrário                                ->  SQLite em dados/luna.db
                                                      (ou no caminho de LUNA_DB)
"""

import os

from ..core.contexto import DADOS
from .base import (ErroArmazenamento, Inscricao, Lembrete, RepositorioInscricoes,
                   RepositorioLembretes, Vencido)
from .sqlite import InscricoesSQLite, LembretesSQLite
from .supabase import InscricoesSupabase, LembretesSupabase

__all__ = ["ErroArmazenamento", "Inscricao", "Lembrete", "Vencido", "RepositorioLembretes",
           "RepositorioInscricoes", "repositorio_lembretes", "repositorio_inscricoes"]


def _supabase() -> tuple[str, str] | None:
    url = os.environ.get("SUPABASE_URL", "").strip()
    chave = os.environ.get("SUPABASE_SECRET_KEY", "").strip()
    return (url, chave) if url and chave else None


def _caminho_sqlite() -> str:
    return os.environ.get("LUNA_DB") or os.path.join(DADOS, "luna.db")


def repositorio_lembretes() -> RepositorioLembretes:
    sb = _supabase()
    return LembretesSupabase(*sb) if sb else LembretesSQLite(_caminho_sqlite())


def repositorio_inscricoes() -> RepositorioInscricoes:
    sb = _supabase()
    return InscricoesSupabase(*sb) if sb else InscricoesSQLite(_caminho_sqlite())
