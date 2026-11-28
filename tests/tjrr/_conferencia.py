"""Casos de TJRR no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

import re

from juscraper.courts.tjrr.download import _get_total_pages
from tests._conferencia import CasoDeConferencia, texto_do_sample

CASOS = (
    # Do #809. Levanta ``ValueError`` próprio, não ``PaginaInesperadaError``: pendente da sessão 2/3.
    CasoDeConferencia(
        "sem o paginador PrimeFaces",
        texto_do_sample("tjrr", "cjsg/single_page.html"),
        lambda html: re.sub(r'<span class="ui-paginator-current">[^<]*</span>', "", html),
        _get_total_pages,
        erro=ValueError,
    ),
)
