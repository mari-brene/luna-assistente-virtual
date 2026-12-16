"""Datas e horas em português falado (luna/core/datas.py)."""

from datetime import datetime

import pytest

from luna.core.datas import descrever, interpretar
from luna.core.relogio import fuso

AGORA = datetime(2026, 12, 15, 10, 0, tzinfo=fuso())  # terça, 10h


@pytest.mark.parametrize("frase, esperado, texto", [
    ("pagar o boleto amanhã às 9", "16/12 09:00", "pagar o boleto"),
    ("pagar o boleto amanhã às 9h30", "16/12 09:30", "pagar o boleto"),
    ("reunião sexta-feira às 14:00", "18/12 14:00", "reunião"),
    ("tomar remédio daqui a 2 horas", "15/12 12:00", "tomar remédio"),
    ("daqui a meia hora tirar o bolo", "15/12 10:30", "tirar o bolo"),
    ("em 10 minutos ver o forno", "15/12 10:10", "ver o forno"),
    ("dia 20/12 às 9 e meia da manhã ligar pro banco", "20/12 09:30", "ligar pro banco"),
    ("ligar pra mãe hoje à noite", "15/12 20:00", "ligar pra mãe"),
    ("beber água às 21h", "15/12 21:00", "beber água"),
    ("beber água às 9h", "16/12 09:00", "beber água"),          # já passou hoje -> amanhã
    ("academia amanhã de manhã", "16/12 09:00", "academia"),
    ("aniversário da Ana dia 5", "05/01 09:00", "aniversário da Ana"),  # dia 5 já passou -> mês que vem
    ("consulta 3 de janeiro às 3", "03/01 15:00", "consulta"),  # "às 3" -> 15h
    ("acordar às 5 da madrugada", "16/12 05:00", "acordar"),
    ("ao meio-dia almoçar", "15/12 12:00", "almoçar"),
    ("sábado à tarde lavar o carro", "19/12 15:00", "lavar o carro"),
    ("depois de amanhã, entregar o trabalho", "17/12 09:00", "entregar o trabalho"),
    ("terça às 10 daily", "22/12 10:00", "daily"),              # dia da semana de hoje -> próxima
    ("a reunião é às 15h", "15/12 15:00", "a reunião é às 15h"),  # frase capenga fica inteira
    ("comprar presente para a Ana amanhã", "16/12 09:00", "comprar presente para a Ana"),
])
def test_interpreta(frase, esperado, texto):
    q = interpretar(frase, AGORA)
    assert q is not None
    assert q.momento.strftime("%d/%m %H:%M") == esperado
    assert q.texto == texto
    assert q.momento > AGORA and q.momento.tzinfo is not None


@pytest.mark.parametrize("frase", [
    "comprar pão", "levar 2 boletos", "a 2 km da casa", "hoje às 8 ir ao médico", "dia 31 de fevereiro",
    "daqui a 0 minutos",
])
def test_sem_data_ou_impossivel(frase):
    assert interpretar(frase, AGORA) is None


def test_descrever():
    def em(d, h):
        return datetime(2026, 12, d, h, 0, tzinfo=fuso())
    assert descrever(em(15, 15), AGORA) == "hoje às 15:00"
    assert descrever(em(16, 9), AGORA) == "amanhã às 09:00"
    assert descrever(em(17, 9), AGORA) == "depois de amanhã às 09:00"
    assert descrever(em(18, 14), AGORA) == "sexta (18/12) às 14:00"
    assert descrever(em(31, 9), AGORA) == "31/12 às 09:00"
    assert descrever(datetime(2027, 1, 3, 9, tzinfo=fuso()), AGORA) == "03/01/2027 às 09:00"
