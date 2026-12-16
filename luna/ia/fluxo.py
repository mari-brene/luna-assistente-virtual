"""Leitura de respostas em streaming (Server-Sent Events) dos provedores de IA."""

import json
from typing import Iterator

import requests

from .gemini import ErroIA


def eventos_sse(resposta: requests.Response, provedor: str) -> Iterator[dict]:
    """Cada `data: {...}` do stream, já decodificado. Para em `data: [DONE]`."""
    try:
        for linha in resposta.iter_lines(decode_unicode=True):
            if not linha or not linha.startswith("data:"):
                continue
            dados = linha[5:].strip()
            if dados == "[DONE]":
                return
            try:
                yield json.loads(dados)
            except ValueError:
                continue
    except requests.RequestException as erro:  # conexão caiu no meio da resposta
        raise ErroIA(f"{provedor}: stream interrompido: {erro}", temporario=True) from erro
    finally:
        resposta.close()
