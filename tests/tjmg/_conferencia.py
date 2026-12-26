"""Casos de TJMG no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from collections.abc import Mapping

from juscraper.courts.tjmg.download import Parametro, _baixar, _build_params, _Consulta
from juscraper.courts.tjmg.schemas import InputCJSGTJMG
from tests._conferencia import CasoDeConferencia, bytes_do_sample, mutacao_que_troca, trocar_o_ultimo
from tests.tjmg._helpers import TAMANHO_DOS_SAMPLES


def _baixar_pagina_1(html: bytes, paginas: list[int] | None = None) -> list:
    """A busca a partir da página 1 já baixada, sem pedir outra: a busca de página única ou ``paginas=[1]``."""

    def pedir(pagina: int, _total: int, _extra: Mapping[str, Parametro]) -> str:
        raise AssertionError(f"a busca de página única pediu a página {pagina}")

    inp = InputCJSGTJMG(pesquisa="dano moral", paginas=paginas, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    return _baixar(inp, html.decode("iso-8859-1"), _Consulta(pedir, lambda: _build_params(inp, 1, 1)), sleep_time=0)


def _contar(html: bytes) -> object:
    """A contagem da página 1, lida antes de qualquer outro pedido."""
    return _baixar_pagina_1(html, [1])


_AVISO_NO_LUGAR_DO_ACORDAO = '<p class="aviso">Nenhum Espelho do Acórdão</p><div class="outro"'.encode("iso-8859-1")

CASOS = (
    CasoDeConferencia(
        "página 1 com acórdãos sem totalLinhas",
        bytes_do_sample("tjmg", "cjsg/results_normal_page_01.html"),
        mutacao_que_troca(b"totalLinhas=", b"outroCampo="),
        _contar,
    ),
    CasoDeConferencia(
        "página 1 sem acórdãos nem o aviso de busca vazia",
        bytes_do_sample("tjmg", "cjsg/no_results.html"),
        mutacao_que_troca(b'<p class="aviso">', b'<p class="outro">'),
        _contar,
    ),
    # A página única com totalLinhas=1 que traz o aviso de nenhum resultado no lugar do acórdão não vira busca vazia.
    CasoDeConferencia(
        "página única com totalLinhas=1 e o aviso de nenhum resultado",
        bytes_do_sample("tjmg", "cjsg/categorizada_repetitivos.html"),
        mutacao_que_troca(b'<div class="caixa_processo"', _AVISO_NO_LUGAR_DO_ACORDAO),
        _baixar_pagina_1,
    ),
    CasoDeConferencia(
        "página 1 com um acórdão a menos que os 10 por página",
        bytes_do_sample("tjmg", "cjsg/results_normal_page_01.html"),
        trocar_o_ultimo(b'<div class="caixa_processo"', b'<div class="outro"'),
        lambda html: _baixar_pagina_1(html, [1]),
        pagina_cheia=True,
    ),
)
