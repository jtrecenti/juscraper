"""Casos de TRF5 no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from collections.abc import Callable

from juscraper.courts._trf.download import _CONTAGEM_RE, DOCUMENTOS, MOVIMENTACOES, TabelaPaginada, paginacao_da_tabela
from tests._conferencia import CasoDeConferencia, bytes_do_sample
from tests._trf.conferencia import caso_da_pagina_cheia


def _sem_contagem(html: bytes) -> bytes:
    """O detalhe sem o ``N resultados encontrados`` dos painéis."""
    return _CONTAGEM_RE.sub("><", html.decode("latin-1")).encode("latin-1")


def _paginar(tabela: TabelaPaginada) -> Callable[[bytes], object]:
    return lambda html: paginacao_da_tabela(html.decode("latin-1"), tabela, "TRF5")


CASOS = (
    *(
        CasoDeConferencia(
            f"cpopg: detalhe sem a contagem da tabela de {tabela.itens}",
            bytes_do_sample("trf5", "cpopg/detail_paginated.html"),
            _sem_contagem,
            _paginar(tabela),
        )
        for tabela in (MOVIMENTACOES, DOCUMENTOS)
    ),
    caso_da_pagina_cheia("trf5"),
)
