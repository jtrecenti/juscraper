"""Peças comuns dos casos do eSAJ no gate de comportamento (``tests/<sigla>/_conferencia.py``)."""
from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial

import juscraper as jus
from juscraper.courts._esaj.parse import cjsg_n_pags

_INPUT_DE_TOTAL = re.compile(r"<input[^>]*totalResultadoAbaRetornoFiltro-[^>]*>")


def sem_input_de_total(html: str) -> str:
    """O HTML sem o input oculto com o total da busca."""
    return _INPUT_DE_TOTAL.sub("", html)


def cjsg_n_pags_do_tribunal(sigla: str) -> Callable[[str], int]:
    """``cjsg_n_pags`` com o tamanho de página do raspador do tribunal."""
    return partial(
        cjsg_n_pags,
        resultados_por_pagina=jus.scraper(sigla).CJSG_RESULTADOS_POR_PAGINA,
        tribunal=sigla.upper(),
    )
