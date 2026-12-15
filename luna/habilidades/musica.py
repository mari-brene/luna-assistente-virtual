"""
Tocar música: abre a busca no YouTube (padrão) ou no Spotify.

O serviço padrão vem de "musica_padrao" no config.json ("youtube" ou
"spotify"); dizer o serviço na frase ("... no Spotify") tem prioridade.
"""

import urllib.parse

from ..core.registro import habilidade

URLS = {
    "youtube": "https://www.youtube.com/results?search_query={}",
    "spotify": "https://open.spotify.com/search/{}",
}
FALAS = {"youtube": "musica_youtube", "spotify": "spotify"}


@habilidade(
    r"^(?:tocar?|toque|coloca|colocar|bota|bote|por) (?P<musica>.+?)(?: (?:no|pelo) (?P<servico>youtube|spotify))?$",
    descricao="Toca música (YouTube ou Spotify)", exemplo="Tocar Legião Urbana", livres=("musica",),
)
def tocar(ctx, musica, servico=None):
    padrao = str(ctx.config.get("musica_padrao", "youtube")).lower()
    servico = servico or (padrao if padrao in URLS else "youtube")
    ctx.abrir_url(URLS[servico].format(urllib.parse.quote(musica)))
    ctx.dizer(FALAS[servico], musica=musica)
