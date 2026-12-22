"""O que outros testes usam de ``test_processos_contract.py``, fora dele para não os acoplar."""

from typing import Any

import responses
from responses.matchers import query_param_matcher

from juscraper.courts.stm.download import BASE_URL
from juscraper.courts.stm.listar_processos_download import build_processos_params
from tests._helpers import load_sample

AER_FISICO: dict[str, Any] = {"orgao": "1ª AUDITORIA(AER) DA 1ª CJM", "meio": "FÍSICO"}


def _add(sample: str, pesquisa: str = "", pagina: int = 1, *, body: str | None = None, **filtros) -> None:
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("stm", f"processos/{sample}") if body is None else body,
        content_type="text/html; charset=UTF-8",
        match=[query_param_matcher(build_processos_params(pesquisa, pagina, **filtros))],
    )


def _add_aer(pagina: int, *, body: str | None = None) -> None:
    _add(f"results_normal_page_{pagina:02d}.html", "", pagina, body=body, **AER_FISICO)
