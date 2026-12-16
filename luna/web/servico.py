"""
Casos de uso da versão web, sem depender de framework HTTP.

A API (api.py) só traduz HTTP <-> estes métodos. Assim a lógica é testável
sem servidor e trocar FastAPI por outro framework não mexe aqui.
"""

import logging
import queue
import threading
from typing import Iterator

from ..armazenamento import Inscricao, repositorio_inscricoes, repositorio_lembretes
from ..avisos import disparar_vencidos
from ..core.assistente import Luna
from ..core.contexto import carregar_config
from ..core.registro import disponiveis
from ..core.resposta import Resposta
from ..push import chave_publica, endpoint_permitido
from .sessoes import RepositorioSessoes

TAMANHO_MAXIMO_FRASE = 500

log = logging.getLogger("luna.servico")


class FraseInvalida(ValueError):
    pass


class PushIndisponivel(Exception):
    pass


class ServicoLuna:
    def __init__(self, config: dict | None = None, sessoes: RepositorioSessoes | None = None):
        self.luna = Luna(config or carregar_config(), plataforma="web")
        self.sessoes = sessoes or RepositorioSessoes()

    def _sessao(self, sessao_id: str | None, conta: str | None):
        sessao, nova = self.sessoes.obter(sessao_id)
        sessao.conta = conta  # a cada chamada: logout no front volta a sessão para anônima
        return sessao, nova

    def iniciar(self, sessao_id: str | None = None, conta: str | None = None) -> dict:
        """Cria (ou retoma) a sessão e devolve a saudação da Luna."""
        sessao, nova = self._sessao(sessao_id, conta)
        resposta = self.luna.saudacao(sessao, exigir_ativacao=False)
        return self._saida(resposta, sessao.id, nova)

    def comando(self, frase: str, sessao_id: str | None = None,
                local: tuple[float, float] | None = None, conta: str | None = None) -> dict:
        frase, sessao, nova = self._preparar(frase, sessao_id, local, conta)
        resposta = self.luna.processar(frase, sessao)
        return self._saida(resposta, sessao.id, nova)

    def comando_em_partes(self, frase: str, sessao_id: str | None = None,
                          local: tuple[float, float] | None = None, conta: str | None = None) -> Iterator[dict]:
        """
        Igual a comando(), mas em streaming: {"tipo": "pedaco", "texto"} enquanto a IA escreve
        e, por último, {"tipo": "resposta", ...} com a resposta completa (a que vale).
        A validação acontece já na chamada (antes de começar a transmitir).
        """
        frase, sessao, nova = self._preparar(frase, sessao_id, local, conta)
        fila: queue.Queue = queue.Queue()

        def trabalhar() -> None:
            try:
                resposta = self.luna.processar(
                    frase, sessao, ao_pedaco=lambda t: fila.put({"tipo": "pedaco", "texto": t})
                )
                fila.put({"tipo": "resposta", **self._saida(resposta, sessao.id, nova)})
            except Exception:  # noqa: BLE001 - o cliente precisa saber que acabou
                log.exception("falha ao processar em streaming")
                fila.put({"tipo": "erro", "detalhe": "Algo deu errado aqui. Tenta de novo?"})
            finally:
                fila.put(None)

        threading.Thread(target=trabalhar, daemon=True).start()

        def transmitir() -> Iterator[dict]:
            while (item := fila.get()) is not None:
                yield item

        return transmitir()

    def _preparar(self, frase: str, sessao_id: str | None, local: tuple[float, float] | None,
                  conta: str | None):
        frase = (frase or "").strip()
        if not frase:
            raise FraseInvalida("A frase está vazia.")
        if len(frase) > TAMANHO_MAXIMO_FRASE:
            raise FraseInvalida(f"A frase passa de {TAMANHO_MAXIMO_FRASE} caracteres.")
        sessao, nova = self._sessao(sessao_id, conta)
        if local is not None:
            lat, lon = local
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise FraseInvalida("Coordenadas inválidas.")
            # arredondadas (~1 km): o suficiente para o clima, sem guardar a posição exata
            sessao.local = (round(lat, 2), round(lon, 2))
        return frase, sessao, nova

    # ------------------------------------------------------------ contas
    def entrar(self, sessao_id: str | None, conta: str) -> dict:
        """Depois do login: os lembretes e avisos feitos como anônimo passam para a conta."""
        sessao, _ = self._sessao(sessao_id, conta)
        movidos = repositorio_lembretes().mover(sessao.id, conta)
        repositorio_inscricoes().mover(sessao.id, conta)
        return {"sessao_id": sessao.id, "lembretes_trazidos": movidos}

    # -------------------------------------------------------------- push
    def chave_push(self) -> dict:
        return {"chave": chave_publica()}

    def inscrever_push(self, sessao_id: str | None, endpoint: str, p256dh: str, auth: str,
                       conta: str | None = None) -> dict:
        if not chave_publica():
            raise PushIndisponivel("notificações desligadas no servidor")
        if not endpoint_permitido(endpoint):
            raise FraseInvalida("Serviço de notificação não reconhecido.")
        sessao, _ = self._sessao(sessao_id, conta)
        repositorio_inscricoes().salvar(Inscricao(endpoint, p256dh, auth, sessao.usuario))
        return {"ok": True}

    def cancelar_push(self, endpoint: str) -> dict:
        repositorio_inscricoes().remover(endpoint)
        return {"ok": True}

    @staticmethod
    def disparar_avisos() -> int:
        return disparar_vencidos()

    def habilidades(self) -> list[dict]:
        return [
            {"nome": h.nome, "descricao": h.descricao, "exemplo": h.exemplo}
            for h in disponiveis("web") if h.exemplo
        ]

    @staticmethod
    def _saida(resposta: Resposta, sessao_id: str, nova: bool) -> dict:
        return {"sessao_id": sessao_id, "nova_sessao": nova, **resposta.para_dict()}
