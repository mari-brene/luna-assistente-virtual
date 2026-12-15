"""
Clima atual e de amanhã via wttr.in (sem chave de API), com comentário da Luna.

De onde vem o lugar, em ordem:
1. cidade dita na frase ("clima em Recife");
2. localização do usuário (a web envia as coordenadas do navegador, se ele permitir);
3. na web, sem nenhuma das duas: a Luna pergunta a cidade;
4. no desktop: a cidade_padrao do config.json (é o computador do próprio usuário).
"""

import re
import urllib.parse

import requests

from ..core.contexto import HEADERS, TIMEOUT
from ..core.personalidade import fala
from ..core.registro import habilidade


def _consultar(alvo: str) -> dict:
    return requests.get(
        f"https://wttr.in/{urllib.parse.quote(alvo)}",
        params={"format": "j1", "lang": "pt"}, headers=HEADERS, timeout=TIMEOUT,
    ).json()


def _descricao(bloco: dict) -> str:
    return (bloco.get("lang_pt") or bloco["weatherDesc"])[0]["value"].lower()


def _nome_da_area(dados: dict) -> str | None:
    """Nome do lugar mais próximo das coordenadas, segundo o wttr.in."""
    try:
        return dados["nearest_area"][0]["areaName"][0]["value"] or None
    except (KeyError, IndexError, TypeError):
        return None


def _comentario(maxima: int, chuva: int) -> str:
    if chuva >= 60:
        return " " + fala("clima_chuva")
    if maxima >= 32:
        return " " + fala("clima_calor")
    if maxima <= 15:
        return " " + fala("clima_frio")
    return ""


def _responder(ctx, alvo: str, nome: str | None, amanha: bool) -> None:
    """alvo: o que vai para o wttr.in (cidade ou "lat,lon"); nome: como falar o lugar."""
    try:
        dados = _consultar(alvo)
        nome = nome or _nome_da_area(dados) or "aí perto de você"
        dia = dados["weather"][1 if amanha else 0]
        chuva = max(int(h["chanceofrain"]) for h in dia["hourly"])
        maxima = int(dia["maxtempC"])
        if amanha:
            texto = fala("clima_amanha", cidade=nome, desc=_descricao(dia["hourly"][4]),
                         min=dia["mintempC"], max=maxima, chuva=chuva)
        else:
            atual = dados["current_condition"][0]
            texto = fala("clima_agora", cidade=nome, temp=atual["temp_C"], desc=_descricao(atual),
                         min=dia["mintempC"], max=maxima)
    except (requests.RequestException, KeyError, IndexError, ValueError, TypeError):
        ctx.dizer("clima_erro", cidade=nome or "aí")
        return
    ctx.falar(texto + _comentario(maxima, chuva))


_HOJE = r"(?: (?:pra |para |de )?hoje| agora| aqui| la)?"
_AMANHA = r"(?: (?:pra |para |de )?(?P<amanha>amanha))?"
_LUGAR = r"(?: (?:la |aqui )?(?:em|de|para|pra|no|na|do|da) (?P<cidade>.+))?$"


@habilidade(
    r"\b(?:clima|tempo|previsao|temperatura)(?: do tempo)?" + _HOJE + _AMANHA + _HOJE + _LUGAR,
    r"\b(?:vai chover|vai fazer (?:frio|calor)|esta (?:frio|calor|chovendo)|faz (?:frio|calor))" + _HOJE + _AMANHA + _LUGAR,
    descricao="Clima de hoje ou amanhã", exemplo="Clima amanhã em Curitiba", livres=("cidade",),
)
def clima(ctx, cidade=None, amanha=None):
    amanha = bool(amanha)
    if cidade:
        _responder(ctx, cidade, cidade, amanha)
    elif ctx.sessao.local:
        lat, lon = ctx.sessao.local
        _responder(ctx, f"{lat:.2f},{lon:.2f}", None, amanha)
    elif ctx.plataforma == "web":
        # num site público não dá para supor a cidade de quem pergunta
        ctx.perguntar(fala("clima_qual_cidade"), continuar=_cidade_respondida, amanha=amanha)
    else:
        padrao = ctx.config.get("cidade_padrao", "São Paulo")
        _responder(ctx, padrao, padrao, amanha)


def _cidade_respondida(ctx, resposta: str, amanha: bool) -> None:
    # "em Curitiba", "pra Recife por favor" -> "Curitiba", "Recife"
    cidade = re.sub(r"^\s*(?:(?:é|e|em|de|pra|para|no|na)\s+)+", "", resposta, flags=re.I)
    cidade = re.sub(r"[\s,.!?]*(?:por favor|pfv|obrigad[ao])?[\s,.!?]*$", "", cidade, flags=re.I).strip()
    if not cidade:
        ctx.dizer("frase_vazia")
        return
    _responder(ctx, cidade, cidade, amanha)
