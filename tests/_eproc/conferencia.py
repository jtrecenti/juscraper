"""Casos do TRF2 e do TRF4 no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from juscraper import _classe
from tests._conferencia import CasoDeConferencia, bytes_do_sample, mutacao_que_troca, responder, trocar_o_ultimo

_PAGINA_1 = "cjsg/results_normal_page_01.html"


def casos(sigla: str) -> tuple[CasoDeConferencia, ...]:
    """Os casos do tribunal; o ``cjpg`` do TRF4 usa a mesma coleta."""
    classe: Any = _classe(sigla)

    def baixar(paginas: list[int] | None, *antes: str) -> Callable[[bytes], Any]:
        return lambda html: classe._cjsg_download(  # noqa: SLF001 - o download do tribunal, com o endereço dele
            classe.INPUT_CJSG(pesquisa="dano moral", paginas=paginas),
            request_fn=responder(*(bytes_do_sample(sigla, sample)() for sample in antes), html),
            sleep_time=0,
            catalogos={},
        )

    return (
        CasoDeConferencia(
            "sem \"N documentos encontrados\"",
            bytes_do_sample(sigla, _PAGINA_1),
            mutacao_que_troca(b"documentos encontrados", b"documentos"),
            baixar([1]),
        ),
        CasoDeConferencia(
            "página 2 sem documentos",
            bytes_do_sample(sigla, "cjsg/results_normal_page_02.html"),
            mutacao_que_troca(b"resultadoItem", b"outroItem"),
            baixar([1, 2], _PAGINA_1),
        ),
        CasoDeConferencia(
            "página única com a contagem positiva e sem documentos",
            bytes_do_sample(sigla, "cjsg/single_page.html"),
            mutacao_que_troca(b"resultadoItem", b"outroItem"),
            baixar(None),
        ),
        CasoDeConferencia(
            "página 1 com um documento a menos que os da página cheia",
            bytes_do_sample(sigla, _PAGINA_1),
            trocar_o_ultimo(b"resultadoItem", b"outroItem"),
            baixar([1]),
            pagina_cheia=True,
        ),
    )
