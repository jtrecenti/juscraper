"""Casos de TJRR no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

import re

from juscraper.courts.tjrr.download import _extract_cdata, _get_total_pages
from tests._conferencia import CasoDeConferencia, mutacao_que_troca, texto_do_sample
from tests.tjrr._helpers import get_datatable_id

CASOS = (
    CasoDeConferencia(
        "sem o paginador PrimeFaces",
        texto_do_sample("tjrr", "cjsg/single_page.html"),
        lambda html: re.sub(r'<span class="ui-paginator-current">[^<]*</span>', "", html),
        _get_total_pages,
    ),
    # A resposta parcial da página 2 sem o ``update`` da tabela pedida (sessão JSF expirada).
    CasoDeConferencia(
        "página 2 sem o update da tabela de acórdãos",
        texto_do_sample("tjrr", "cjsg/step_03_pagina_02.xml"),
        mutacao_que_troca('<update id="formPesquisa:', '<update id="outroForm:'),
        lambda xml: _extract_cdata(xml, get_datatable_id(), 2),
    ),
)
