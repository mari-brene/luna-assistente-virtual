"""
Avisos de lembretes com hora marcada.

disparar_vencidos() pega os lembretes cuja hora chegou, manda notificação para
todos os aparelhos inscritos do usuário e marca como avisados. A API chama
isso a cada 30 s (luna/web/api.py); o workflow manter-acordada.yml evita que
o servidor do Render durma.
"""

import logging
from datetime import datetime

from .armazenamento import ErroArmazenamento, repositorio_inscricoes, repositorio_lembretes
from .core.relogio import agora
from .push import ErroPush, chave_publica, enviar

log = logging.getLogger("luna.avisos")

MORTAS = (404, 410)  # inscrição expirada/cancelada: apaga


def disparar_vencidos(momento: datetime | None = None) -> int:
    """Avisa os lembretes vencidos. Devolve quantas notificações foram entregues."""
    if not chave_publica():
        return 0
    lembretes, inscricoes = repositorio_lembretes(), repositorio_inscricoes()
    entregues = 0
    try:
        vencidos = lembretes.vencidos(momento or agora())
    except ErroArmazenamento as erro:
        log.error("não consegui buscar lembretes vencidos: %s", erro)
        return 0
    for lembrete in vencidos:
        dados = {
            "titulo": "⏰ Lembrete da Luna",
            "corpo": lembrete.texto,
            "tag": f"lembrete-{lembrete.id}",
            "url": "/?comando=ver%20lembretes",
        }
        try:
            for inscricao in inscricoes.listar(lembrete.usuario):
                try:
                    status = enviar(inscricao, dados)
                except ErroPush as erro:
                    log.warning("push falhou: %s", erro)
                    continue
                if status in MORTAS:
                    inscricoes.remover(inscricao.endpoint)
                elif status < 300:
                    entregues += 1
                else:
                    log.warning("serviço de push respondeu %s", status)
            lembretes.marcar_avisado(lembrete.id)
        except ErroArmazenamento as erro:
            log.error("falha ao avisar o lembrete %s: %s", lembrete.id, erro)
    if vencidos:
        log.info("%d lembrete(s) vencido(s), %d notificação(ões) entregue(s)", len(vencidos), entregues)
    return entregues
