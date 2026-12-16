"""
Voz neural da Luna (bem mais natural que a voz robótica do sistema).

Usa as vozes neurais do Microsoft Edge (pacote `edge-tts`, gratuito e sem chave).
O áudio sai em MP3 e fica em cache na memória: saudações e respostas repetidas
não são sintetizadas de novo. Se a síntese falhar, o front cai para a voz do
navegador (speechSynthesis) sozinho.

Variáveis (opcionais):
    LUNA_VOZ      voz em português (padrão pt-BR-FranciscaNeural; outra boa: pt-BR-ThalitaNeural)
    LUNA_VOZ_EN   voz em inglês (padrão en-US-AriaNeural)
    LUNA_VOZ_NEURAL=0   desliga (o front usa a voz do navegador)
"""

import hashlib
import logging
import os
import re
import threading
from collections import OrderedDict

log = logging.getLogger("luna.voz")

VOZES_PADRAO = {
    "pt": "pt-BR-FranciscaNeural",
    "en": "en-US-AriaNeural",
    "es": "es-MX-DaliaNeural",
    "fr": "fr-FR-DeniseNeural",
    "it": "it-IT-ElsaNeural",
    "de": "de-DE-KatjaNeural",
}
TAMANHO_MAXIMO = 500
CACHE_MAXIMO = 300
EMOJI = re.compile(r"[\U0001F000-\U0001FAFF☀-➿️‍]")


class VozIndisponivel(Exception):
    pass


def ligada() -> bool:
    if os.environ.get("LUNA_VOZ_NEURAL", "1").strip() in ("0", "false", "nao", "não"):
        return False
    try:
        import edge_tts  # noqa: F401
    except ImportError:
        return False
    return True


def voz_para(idioma: str) -> str:
    idioma = (idioma or "pt")[:2].lower()
    if idioma == "pt":
        return os.environ.get("LUNA_VOZ") or VOZES_PADRAO["pt"]
    if idioma == "en":
        return os.environ.get("LUNA_VOZ_EN") or VOZES_PADRAO["en"]
    return VOZES_PADRAO.get(idioma, VOZES_PADRAO["pt"])


def limpar(texto: str) -> str:
    """Tira emojis e espaços repetidos (a voz leria "rosto sorridente")."""
    return re.sub(r"\s{2,}", " ", EMOJI.sub("", texto or "")).strip()[:TAMANHO_MAXIMO]


class _Cache:
    def __init__(self, maximo: int):
        self.maximo = maximo
        self._dados: OrderedDict[str, bytes] = OrderedDict()
        self._trava = threading.Lock()

    def obter(self, chave: str) -> bytes | None:
        with self._trava:
            if chave in self._dados:
                self._dados.move_to_end(chave)
                return self._dados[chave]
        return None

    def guardar(self, chave: str, audio: bytes) -> None:
        with self._trava:
            self._dados[chave] = audio
            self._dados.move_to_end(chave)
            while len(self._dados) > self.maximo:
                self._dados.popitem(last=False)


_cache = _Cache(CACHE_MAXIMO)


async def _edge(texto: str, voz: str) -> bytes:
    import edge_tts

    audio = bytearray()
    async for pedaco in edge_tts.Communicate(texto, voz, rate="+5%").stream():
        if pedaco.get("type") == "audio":
            audio.extend(pedaco["data"])
    return bytes(audio)


async def sintetizar(texto: str, idioma: str = "pt", motor=None) -> bytes:
    """MP3 da frase. `motor` (async texto, voz -> bytes) só é trocado nos testes."""
    texto = limpar(texto)
    if not texto:
        raise VozIndisponivel("texto vazio")
    voz = voz_para(idioma)
    chave = hashlib.sha256(f"{voz}|{texto}".encode()).hexdigest()
    guardado = _cache.obter(chave)
    if guardado:
        return guardado
    try:
        audio = await (motor or _edge)(texto, voz)
    except Exception as erro:  # noqa: BLE001 - qualquer falha do serviço vira fallback no front
        log.warning("síntese neural falhou (%s): %s", voz, erro)
        raise VozIndisponivel(str(erro)) from erro
    if not audio:
        raise VozIndisponivel("áudio vazio")
    _cache.guardar(chave, audio)
    return audio
