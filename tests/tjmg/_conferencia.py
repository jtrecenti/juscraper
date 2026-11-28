"""Casos de TJMG no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjmg.download import _contagem
from tests._conferencia import CasoDeConferencia, bytes_do_sample, trocar


def _contar(html: bytes) -> object:
    return _contagem(html.decode("iso-8859-1"), 10)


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
)
