"""Voz neural: limpeza do texto, escolha da voz, cache e falhas (sem rede: motor simulado)."""

import asyncio

import pytest

from luna import voz_neural


def rodar(coro):
    return asyncio.run(coro)


def test_limpa_emojis_e_corta():
    assert voz_neural.limpar("Anotado: pão ✅  😎 ") == "Anotado: pão"
    assert len(voz_neural.limpar("a" * 900)) == voz_neural.TAMANHO_MAXIMO


def test_voz_por_idioma(monkeypatch):
    monkeypatch.delenv("LUNA_VOZ", raising=False)
    assert voz_neural.voz_para("pt") == "pt-BR-FranciscaNeural"
    assert voz_neural.voz_para("en-US") == "en-US-AriaNeural"
    assert voz_neural.voz_para("xx") == "pt-BR-FranciscaNeural"
    monkeypatch.setenv("LUNA_VOZ", "pt-BR-ThalitaNeural")
    assert voz_neural.voz_para("pt") == "pt-BR-ThalitaNeural"


def test_cache_evita_sintetizar_de_novo():
    chamadas = []

    async def motor(texto, voz):
        chamadas.append((texto, voz))
        return b"ID3-mp3-falso"

    assert rodar(voz_neural.sintetizar("Oi, eu sou a Luna! 🌙", "pt", motor)) == b"ID3-mp3-falso"
    rodar(voz_neural.sintetizar("Oi, eu sou a Luna!", "pt", motor))  # mesmo texto sem emoji: cache
    assert chamadas == [("Oi, eu sou a Luna!", "pt-BR-FranciscaNeural")]


def test_falhas_viram_voz_indisponivel():
    async def falha(texto, voz):
        raise ConnectionError("sem rede")

    async def vazio(texto, voz):
        return b""

    for m in (falha, vazio):
        with pytest.raises(voz_neural.VozIndisponivel):
            rodar(voz_neural.sintetizar(f"frase {id(m)}", "pt", m))
    with pytest.raises(voz_neural.VozIndisponivel):
        rodar(voz_neural.sintetizar("🌙", "pt", falha))  # só emoji: nada para falar


def test_desligada_por_variavel(monkeypatch):
    monkeypatch.setenv("LUNA_VOZ_NEURAL", "0")
    assert voz_neural.ligada() is False
