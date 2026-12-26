"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

from typing import Any

from juscraper.courts.trf3.cjsg_download import build_cjsg_payload
from juscraper.courts.trf3.cjsg_schemas import BASE_DA_INSTANCIA, InputCJSGTRF3
from tests.trf3._cjsg_mock import TAMANHO_DOS_SAMPLES

SEMESTRE: dict[str, Any] = {
    "data_julgamento_inicio": "2026-01-01",
    "data_julgamento_fim": "2026-06-30",
    "tamanho_pagina": TAMANHO_DOS_SAMPLES,
    "turmas_recursais": False,
}


def filtros_da_base(base_do_portal: str) -> dict[str, Any]:
    """Os filtros do ``cjsg`` que levam a busca a uma base só do portal, como ``turmas_recursais``."""
    return next(
        {"base": base, "segundo_grau": instancia == "segundo_grau", "turmas_recursais": instancia == "turma_recursal"}
        for base, bases in BASE_DA_INSTANCIA.items()
        for instancia, do_portal in bases.items()
        if do_portal == base_do_portal
    )


def _semestre(pesquisa: str, base: str = "acordaos") -> dict[str, str]:
    """POST body for ``SEMESTRE``: julgamento between 01/01/2026 and 30/06/2026."""
    filtros = InputCJSGTRF3.model_validate(
        {
            "pesquisa": pesquisa,
            **filtros_da_base(base),
            "data_julgamento_inicio": "01/01/2026",
            "data_julgamento_fim": "30/06/2026",
            "tamanho_pagina": TAMANHO_DOS_SAMPLES,
        }
    )
    return build_cjsg_payload(filtros)
