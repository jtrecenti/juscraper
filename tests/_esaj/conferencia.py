"""Peças comuns dos casos do eSAJ no gate de comportamento (``tests/<sigla>/_conferencia.py``)."""
from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial

import juscraper as jus
from juscraper.courts._esaj.parse import cjsg_contagem
from juscraper.utils.pagination import Contagem
from tests._conferencia import CasoDeConferencia, texto_do_sample, trocar_o_ultimo

_INPUT_DE_TOTAL = re.compile(r"<input[^>]*totalResultadoAbaRetornoFiltro-[^>]*>")


def sem_input_de_total(html: str) -> str:
    """O HTML sem o input oculto com o total da busca."""
    return _INPUT_DE_TOTAL.sub("", html)


def cjsg_contagem_do_tribunal(sigla: str) -> Callable[[str], Contagem[int]]:
    """``cjsg_contagem``, a contagem do download, com o tamanho de página do raspador do tribunal."""
    return partial(
        cjsg_contagem,
        resultados_por_pagina=jus.scraper(sigla).CJSG_RESULTADOS_POR_PAGINA,
        tribunal=sigla.upper(),
    )


def caso_da_pagina_cheia(sigla: str) -> CasoDeConferencia:
    """A página 1 real do cjsg com uma linha a menos: o tamanho de página do raspador é conferido."""
    por_pagina = jus.scraper(sigla).CJSG_RESULTADOS_POR_PAGINA
    return CasoDeConferencia(
        f"cjsg: página 1 com uma linha a menos que o tamanho de página do tribunal ({por_pagina} por página)",
        texto_do_sample(sigla, "cjsg/results_normal_page_01.html"),
        trocar_o_ultimo('class="fundocinza1"', 'class="outraLinha"'),
        cjsg_contagem_do_tribunal(sigla),
        pagina_cheia=True,
    )
