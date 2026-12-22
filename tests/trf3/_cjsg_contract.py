"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

from juscraper.courts.trf3.cjsg_download import build_cjsg_payload
from juscraper.courts.trf3.cjsg_schemas import InputCJSGTRF3

SEMESTRE = {"data_julgamento_inicio": "2026-01-01", "data_julgamento_fim": "2026-06-30"}


def _semestre(pesquisa: str, base: str = "acordaos") -> dict[str, str]:
    """POST body for ``SEMESTRE``: julgamento between 01/01/2026 and 30/06/2026."""
    filtros = InputCJSGTRF3.model_validate(
        {
            "pesquisa": pesquisa,
            "base": base,
            "data_julgamento_inicio": "01/01/2026",
            "data_julgamento_fim": "30/06/2026",
        }
    )
    return build_cjsg_payload(filtros)
