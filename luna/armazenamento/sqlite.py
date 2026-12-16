"""Lembretes e inscrições de push em SQLite local: o padrão no desktop e em desenvolvimento."""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from ..core.relogio import agora, fuso
from .base import ErroArmazenamento, Inscricao, Lembrete, Vencido


class _BancoSQLite:
    def __init__(self, caminho: str):
        self.caminho = caminho

    @contextmanager
    def _conexao(self) -> Iterator[sqlite3.Connection]:
        """Abre, faz commit (ou rollback) e fecha. Cria/migra as tabelas se preciso."""
        try:
            os.makedirs(os.path.dirname(self.caminho) or ".", exist_ok=True)
            con = sqlite3.connect(self.caminho)
        except (OSError, sqlite3.Error) as erro:
            raise ErroArmazenamento(str(erro)) from erro
        try:
            _migrar(con)
            with con:
                yield con
        except sqlite3.Error as erro:
            raise ErroArmazenamento(str(erro)) from erro
        finally:
            con.close()


def _migrar(con: sqlite3.Connection) -> None:
    con.execute(
        "CREATE TABLE IF NOT EXISTS lembretes ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT, texto TEXT NOT NULL, criado_em TEXT NOT NULL,"
        " usuario TEXT NOT NULL DEFAULT 'local')"
    )
    colunas = {linha[1] for linha in con.execute("PRAGMA table_info(lembretes)")}
    if "usuario" not in colunas:  # banco criado por versão antiga
        con.execute("ALTER TABLE lembretes ADD COLUMN usuario TEXT NOT NULL DEFAULT 'local'")
    if "quando" not in colunas:
        con.execute("ALTER TABLE lembretes ADD COLUMN quando TEXT")  # ISO em UTC
        con.execute("ALTER TABLE lembretes ADD COLUMN avisado INTEGER NOT NULL DEFAULT 0")
    con.execute("CREATE INDEX IF NOT EXISTS idx_lembretes_usuario ON lembretes (usuario)")
    con.execute(
        "CREATE TABLE IF NOT EXISTS inscricoes_push ("
        " endpoint TEXT PRIMARY KEY, usuario TEXT NOT NULL, p256dh TEXT NOT NULL, auth TEXT NOT NULL)"
    )


def _utc(momento: datetime) -> str:
    return momento.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


class LembretesSQLite(_BancoSQLite):
    def adicionar(self, usuario: str, texto: str, momento: datetime | None = None) -> None:
        with self._conexao() as con:
            con.execute(
                "INSERT INTO lembretes (texto, criado_em, usuario, quando) VALUES (?, ?, ?, ?)",
                (texto, agora().strftime("%d/%m %H:%M"), usuario, _utc(momento) if momento else None),
            )

    def listar(self, usuario: str) -> list[Lembrete]:
        with self._conexao() as con:
            linhas = con.execute(
                "SELECT id, texto, criado_em, quando, avisado FROM lembretes WHERE usuario = ? ORDER BY id",
                (usuario,),
            ).fetchall()
        return [
            Lembrete(i, t, c, datetime.fromisoformat(q).astimezone(fuso()) if q else None, bool(a))
            for i, t, c, q, a in linhas
        ]

    def remover(self, usuario: str, lembrete_id: int) -> None:
        with self._conexao() as con:
            con.execute("DELETE FROM lembretes WHERE id = ? AND usuario = ?", (lembrete_id, usuario))

    def limpar(self, usuario: str) -> None:
        with self._conexao() as con:
            con.execute("DELETE FROM lembretes WHERE usuario = ?", (usuario,))

    def vencidos(self, ate: datetime) -> list[Vencido]:
        with self._conexao() as con:
            linhas = con.execute(
                "SELECT id, usuario, texto FROM lembretes WHERE avisado = 0 AND quando IS NOT NULL"
                " AND quando <= ? ORDER BY quando LIMIT 100",
                (_utc(ate),),
            ).fetchall()
        return [Vencido(*linha) for linha in linhas]

    def marcar_avisado(self, lembrete_id: int) -> None:
        with self._conexao() as con:
            con.execute("UPDATE lembretes SET avisado = 1 WHERE id = ?", (lembrete_id,))

    def mover(self, de: str, para: str) -> int:
        with self._conexao() as con:
            return con.execute("UPDATE lembretes SET usuario = ? WHERE usuario = ?", (para, de)).rowcount


class InscricoesSQLite(_BancoSQLite):
    def salvar(self, inscricao: Inscricao) -> None:
        with self._conexao() as con:
            con.execute(
                "INSERT INTO inscricoes_push (endpoint, usuario, p256dh, auth) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(endpoint) DO UPDATE SET usuario = excluded.usuario,"
                " p256dh = excluded.p256dh, auth = excluded.auth",
                (inscricao.endpoint, inscricao.usuario, inscricao.p256dh, inscricao.auth),
            )

    def listar(self, usuario: str) -> list[Inscricao]:
        with self._conexao() as con:
            linhas = con.execute(
                "SELECT endpoint, p256dh, auth, usuario FROM inscricoes_push WHERE usuario = ?", (usuario,)
            ).fetchall()
        return [Inscricao(*linha) for linha in linhas]

    def remover(self, endpoint: str) -> None:
        with self._conexao() as con:
            con.execute("DELETE FROM inscricoes_push WHERE endpoint = ?", (endpoint,))

    def mover(self, de: str, para: str) -> int:
        with self._conexao() as con:
            return con.execute("UPDATE inscricoes_push SET usuario = ? WHERE usuario = ?", (para, de)).rowcount
