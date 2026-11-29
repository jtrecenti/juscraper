"""Casos de TJMG no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjmg.download import _baixar_lista, _contagem, _Lista
from tests._conferencia import CasoDeConferencia, bytes_do_sample, trocar


def _contar(html: bytes) -> object:
    return _contagem(html.decode("iso-8859-1"), 10)


def _baixar(html: bytes) -> list:
    """A lista com ``paginas=None`` a partir da página 1 já baixada; a busca de página única não pede outra."""

    def buscar(pagina: int, _total: int) -> str:
        raise AssertionError(f"a busca de página única pediu a página {pagina}")

    results: list = []
    _baixar_lista(results, buscar, _Lista(None, [], html.decode("iso-8859-1")), None, 10, 0)
    return results


_AVISO_NO_LUGAR_DO_ACORDAO = '<p class="aviso">Nenhum Espelho do Acórdão</p><div class="outro"'.encode("iso-8859-1")

CASOS = (
    CasoDeConferencia(
        "página 1 com acórdãos sem totalLinhas",
        bytes_do_sample("tjmg", "cjsg/results_normal_page_01.html"),
        trocar(b"totalLinhas=", b"outroCampo="),
        _contar,
    ),
    CasoDeConferencia(
        "página 1 sem acórdãos nem o aviso de busca vazia",
        bytes_do_sample("tjmg", "cjsg/no_results.html"),
        trocar(b'<p class="aviso">', b'<p class="outro">'),
        _contar,
    ),
    # A página única com totalLinhas=1 que traz o aviso de nenhum resultado no lugar do acórdão não vira busca vazia.
    CasoDeConferencia(
        "página única com totalLinhas=1 e o aviso de nenhum resultado",
        bytes_do_sample("tjmg", "cjsg/categorizada_repetitivos.html"),
        trocar(b'<div class="caixa_processo"', _AVISO_NO_LUGAR_DO_ACORDAO),
        _baixar,
    ),
)
