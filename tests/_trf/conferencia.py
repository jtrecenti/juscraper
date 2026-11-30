"""Peças comuns dos casos da família ``_trf`` no gate de comportamento (``tests/<sigla>/_conferencia.py``)."""
from __future__ import annotations

from collections.abc import Callable

from juscraper.courts._trf.download import LINHAS_POR_PAGINA, MOVIMENTACOES, TabelaPaginada, paginacao_da_tabela
from tests._conferencia import CasoDeConferencia, bytes_do_sample


def sem_a_ultima_linha(tabela: TabelaPaginada) -> Callable[[bytes], bytes]:
    """Mutação que tira a última linha do ``<tbody>`` da ``tabela`` no detalhe (em latin-1)."""

    def mutar(html: bytes) -> bytes:
        texto = html.decode("latin-1")
        abertura = tabela.tbody.search(texto)
        assert abertura is not None, f"o detalhe não tem a tabela de {tabela.itens}"
        fim = texto.index("</tbody>", abertura.end())
        ultima = texto.rindex("<tr", abertura.end(), fim)
        return (texto[:ultima] + texto[fim:]).encode("latin-1")

    return mutar


def caso_da_pagina_cheia(sigla: str) -> CasoDeConferencia:
    """O detalhe real de várias páginas de movimentações com uma linha a menos na página 1."""
    return CasoDeConferencia(
        f"cpopg: página 1 das movimentações com uma linha a menos que as {LINHAS_POR_PAGINA} por página",
        bytes_do_sample(sigla, "cpopg/detail_paginated.html"),
        sem_a_ultima_linha(MOVIMENTACOES),
        lambda html: paginacao_da_tabela(html.decode("latin-1"), MOVIMENTACOES, sigla.upper()),
        pagina_cheia=True,
    )
