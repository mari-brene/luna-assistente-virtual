"""
Datas e horas em português falado: "amanhã às 9", "sexta à tarde", "daqui a 2 horas",
"dia 20/12 às 14h30", "hoje à noite"...

interpretar() acha a expressão de tempo numa frase e devolve o momento (no fuso da
Luna) e o resto da frase, sem a expressão: "pagar o boleto amanhã às 9" ->
(amanhã 09:00, "pagar o boleto").

Regras de bom senso:
- só a data ("amanhã") -> 9h da manhã;
- só a hora ("às 15h") -> hoje, ou amanhã se já passou;
- "às 3" sem período -> 15h (de 1 a 7 sem "da manhã"/"madrugada" vira tarde);
- dia da semana -> o próximo (na sexta, dito numa sexta, é a da semana que vem);
- "dia 5" que já passou -> mês que vem.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from .relogio import agora as agora_padrao
from .texto import normalizar_com_mapa, para_numero

SEMANA = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
NOMES_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MESES = {m: i for i, m in enumerate(
    ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
     "agosto", "setembro", "outubro", "novembro", "dezembro"], 1)}
PERIODOS = {"madrugada": 3, "manha": 9, "tarde": 15, "noite": 20}
HORA_PADRAO = 9

_N = r"\d{1,3}|uma?|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|quinze|vinte|trinta|quarenta|meia"
_UNIDADE = r"(?P<u>minutos?|min|horas?|h|dias?|semanas?)"

RELATIVO = re.compile(
    rf"\b(?:daqui (?:a )?|dentro de |em )(?P<n>{_N}) {_UNIDADE}\b"
    rf"|\bdaqui (?:a )?(?P<n2>uma?|meia) (?P<u2>hora|horinha)\b"
)
DIA = re.compile(
    r"\b(?P<depois>depois de amanha)\b"
    r"|\b(?P<amanha>amanha)\b(?! (?:de )?(?:manha|tarde|noite)\b(?! ))"  # "amanhã" sozinho
    r"|\b(?P<amanha2>amanha)\b"
    r"|\b(?P<hoje>hoje)\b"
    r"|\b(?:(?:na|no|nessa|nesse|nesta|neste|proxima|proximo|essa|esse) )*"
    r"(?P<semana>segunda|terca|quarta|quinta|sexta|sabado|domingo)(?: feira)?\b"
    r"|\b(?:(?:no|em) )?dia (?P<dia>\d{1,2})(?: (?:de )?(?P<mes>\d{1,2}|"
    + "|".join(MESES) + r"))?\b"
    r"|\b(?P<dia2>\d{1,2}) de (?P<mes2>" + "|".join(MESES) + r")\b"
)
HORA = re.compile(
    # "às 9", "às 9h30", "às 14 00", "pras 9 e meia", "9h", "10 horas", "meio-dia"
    r"\b(?:(?:as|a|ao|pras|pra|para as|pelas|ate as) )?"
    r"(?:(?P<meio>meio dia|meia noite)"
    r"|(?P<h>\d{1,2})(?:h(?P<m1>\d{2})?\b|(?: horas?)\b| (?P<m2>\d{2})\b)?"
    r"(?: e (?P<meia>meia|quinze|\d{1,2})(?: minutos)?\b)?)"
    r"(?: (?:da|de|a) (?P<per>manha|tarde|noite|madrugada)\b)?"
)
PERIODO = re.compile(r"\b(?:de|a|pela|na|nesta|esta) (?P<per>manha|tarde|noite|madrugada)\b")
# conectivos que sobram nas pontas quando a expressão de tempo sai da frase
SOBRAS = re.compile(r"^(?:[,.;:!?\s-]|(?:de|para|pra|que|e)\s)+|(?:[,.;:!?\s-]|\s(?:de|para|pra|que|e|as|a|ao|no|na|em))+$",
                    re.IGNORECASE)
# "a reunião é às 15h": sem a hora a frase fica capenga ("a reunião é"), então guarda inteira
FRASE_CAPENGA = re.compile(r"\b(?:é|e|era|será|sera|vai ser|fica|ficou|marcad[ao]|agendad[ao])$", re.IGNORECASE)


@dataclass(frozen=True)
class Quando:
    momento: datetime
    texto: str  # a frase sem a expressão de tempo


def _hora(m: re.Match, prefixada: bool) -> tuple[int, int] | None:
    """Hora e minuto de um match de HORA; None se for só um número solto ("2 boletos")."""
    if m.group("meio"):
        return (12, 0) if m.group("meio") == "meio dia" else (0, 0)
    h = int(m.group("h"))
    tem_marca = m.group(0).split()[-1:] != [m.group("h")] or m.group("m1") or m.group("m2") or m.group("meia")
    if not (prefixada or tem_marca or m.group("per")):
        return None
    minuto = int(m.group("m1") or m.group("m2") or 0)
    if m.group("meia"):
        minuto = 30 if m.group("meia") == "meia" else int(para_numero(m.group("meia")) or 0)
    if h > 23 or minuto > 59:
        return None
    per = m.group("per")
    if per in ("tarde", "noite") and h < 12:
        h += 12
    elif per is None and 1 <= h <= 7:
        h += 12  # "às 3" quase sempre é 15h
    return h, minuto


def _achar_hora(norm: str, ocupados: list[tuple[int, int]]) -> tuple[tuple[int, int], tuple[int, int]] | None:
    for m in HORA.finditer(norm):
        if not m.group(0).strip() or any(a < m.end() and m.start() < b for a, b in ocupados):
            continue
        prefixada = bool(re.match(r"(?:as|a|ao|pras|pra|para as|pelas|ate as) ", m.group(0)))
        if prefixada and m.group(0).startswith("a ") and not (m.group("meio") or m.group("per")):
            prefixada = False  # "a 2 km" não é hora; "a meia-noite" e "a 1 da tarde" são
        hm = _hora(m, prefixada)
        if hm:
            return hm, (m.start(), m.end())
    return None


def _proxima(momento: datetime, base: datetime, passo: str) -> datetime:
    while momento <= base:
        if passo == "dia":
            momento += timedelta(days=1)
        elif passo == "mes":
            mes = momento.month % 12 + 1
            momento = momento.replace(year=momento.year + (mes == 1), month=mes)
        else:
            momento = momento.replace(year=momento.year + 1)
    return momento


def interpretar(frase: str, agora: datetime | None = None) -> Quando | None:
    """Acha a data/hora na frase. None se não houver expressão de tempo."""
    agora = (agora or agora_padrao()).replace(second=0, microsecond=0)
    norm, mapa = normalizar_com_mapa(frase)
    trechos: list[tuple[int, int]] = []

    rel = RELATIVO.search(norm)
    if rel:
        n = para_numero(rel.group("n") or rel.group("n2")) or 0
        unidade = rel.group("u") or rel.group("u2")
        if unidade.startswith(("min",)):
            delta = timedelta(minutes=n)
        elif unidade.startswith(("hora", "h")):
            delta = timedelta(hours=n)
        elif unidade.startswith("dia"):
            delta = timedelta(days=n)
        else:
            delta = timedelta(weeks=n)
        if delta <= timedelta(0):
            return None
        trechos.append(rel.span())
        momento = agora + delta
        return Quando(momento, _resto(frase, norm, mapa, trechos))

    data = None
    passo = "dia"
    d = DIA.search(norm)
    if d:
        trechos.append(d.span())
        hoje = agora.replace(hour=0, minute=0)
        if d.group("depois"):
            data = hoje + timedelta(days=2)
        elif d.group("amanha") or d.group("amanha2"):
            data = hoje + timedelta(days=1)
        elif d.group("hoje"):
            data = hoje
        elif d.group("semana"):
            dias = (SEMANA[d.group("semana")] - agora.weekday()) % 7 or 7
            data = hoje + timedelta(days=dias)
        else:
            dia = int(d.group("dia") or d.group("dia2"))
            mes_txt = d.group("mes") or d.group("mes2")
            mes = (int(mes_txt) if mes_txt and mes_txt.isdigit() else MESES.get(mes_txt or "")) or agora.month
            try:
                data = hoje.replace(month=mes, day=dia)
            except ValueError:
                return None
            passo = "ano" if mes_txt else "mes"

    hora = _achar_hora(norm, trechos)
    if hora:
        (h, minuto), span = hora
        trechos.append(span)
    else:
        p = PERIODO.search(norm)
        if p and not any(a <= p.start() < b for a, b in trechos):
            h, minuto = PERIODOS[p.group("per")], 0
            trechos.append(p.span())
        elif data is None:
            return None
        else:
            h, minuto = HORA_PADRAO, 0

    if data is None:
        momento = _proxima(agora.replace(hour=h, minute=minuto), agora, "dia")
    else:
        momento = data.replace(hour=h, minute=minuto)
        if momento <= agora and passo != "dia":
            momento = _proxima(momento, agora, passo)
        elif momento <= agora and d and d.group("hoje"):
            return None  # "hoje às 8" quando já são 10h: não dá para voltar no tempo
    return Quando(momento, _resto(frase, norm, mapa, trechos))


def _resto(frase: str, norm: str, mapa: list[int], trechos: list[tuple[int, int]]) -> str:
    """A frase original sem os trechos de tempo (com acentos e maiúsculas preservados)."""
    cortes = sorted((mapa[a], mapa[b - 1] + 1) for a, b in trechos if b > a)
    partes, pos = [], 0
    for inicio, fim in cortes:
        partes.append(frase[pos:inicio])
        pos = max(pos, fim)
    partes.append(frase[pos:])
    texto = re.sub(r"\s{2,}", " ", " ".join(p.strip() for p in partes if p.strip()))
    texto = re.sub(r"\s+([,.;:!?])", r"\1", texto)
    anterior = None
    while anterior != texto:
        anterior, texto = texto, SOBRAS.sub("", texto).strip()
    if FRASE_CAPENGA.search(texto):
        texto = frase.strip(" ,.;:!?")
    return texto


def descrever(momento: datetime, agora: datetime | None = None) -> str:
    """'hoje às 15:00', 'amanhã às 09:00', 'sexta (18/12) às 14:00', '20/01/2027 às 09:00'."""
    agora = agora or agora_padrao()
    momento = momento.astimezone(agora.tzinfo) if momento.tzinfo and agora.tzinfo else momento
    dias = (momento.date() - agora.date()).days
    hora = momento.strftime("%H:%M")
    if dias == 0:
        return f"hoje às {hora}"
    if dias == 1:
        return f"amanhã às {hora}"
    if dias == 2:
        return f"depois de amanhã às {hora}"
    if 2 < dias < 7:
        return f"{NOMES_SEMANA[momento.weekday()]} ({momento:%d/%m}) às {hora}"
    if momento.year == agora.year:
        return f"{momento:%d/%m} às {hora}"
    return f"{momento:%d/%m/%Y} às {hora}"
