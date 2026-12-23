"""Partição de um intervalo de datas em janelas contíguas, sem dia em comum.

A divisão por data (:mod:`juscraper.utils.divisao_por_data`) e a coleta
integral do STF partem as janelas por estas regras.
"""
from __future__ import annotations

import itertools
from datetime import date, timedelta


def partir_em(inicio: date, fim: date, partes: int) -> list[tuple[date, date]]:
    """``inicio`` a ``fim`` (inclusivos) em ``partes`` janelas contíguas, sem dia em comum; a mais antiga primeiro.

    As janelas têm o mesmo número de dias, ou um a mais, e nunca ficam
    vazias: com menos dias que ``partes``, sai uma janela por dia. A sobra
    vai para as mais antigas: com duas partes, é :func:`partir_ao_meio`.

    Raises:
        ValueError: Se ``inicio`` não vem antes de ``fim``, ou com menos de duas ``partes``.
    """
    if inicio >= fim or partes < 2:
        raise ValueError(f"Janela de {inicio} a {fim} não pode ser cortada em {partes} partes.")
    dias = (fim - inicio).days + 1
    partes = min(partes, dias)
    limites = [inicio + timedelta(days=-(-dias * parte // partes)) for parte in range(partes + 1)]
    return [(comeco, seguinte - timedelta(days=1)) for comeco, seguinte in itertools.pairwise(limites)]


def partir_ao_meio(inicio: date, fim: date) -> tuple[tuple[date, date], tuple[date, date]]:
    """As duas metades de ``inicio`` a ``fim`` (inclusivos), contíguas e sem dia em comum; a mais antiga primeiro.

    A coleta integral do STF parte a janela por esta regra.

    Raises:
        ValueError: Se ``inicio`` não vem antes de ``fim``: o dia único não se parte, e quem chama
            decide antes o que fazer com ele.
    """
    if inicio >= fim:
        raise ValueError(f"Janela de {inicio} a {fim} não pode ser partida ao meio.")
    antiga, recente = partir_em(inicio, fim, 2)
    return antiga, recente
