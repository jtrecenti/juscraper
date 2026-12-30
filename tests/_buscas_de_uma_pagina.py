"""Registros de busca de uma página fora dos cenários de ``tests/_cjsg_samples_contract.py``, comuns a vários testes."""
from __future__ import annotations

import json
import re
from collections.abc import Callable

import responses

from juscraper import _SCRAPERS
from juscraper.courts.tjto.download import BASE_URL as TJTO_URL
from tests._helpers import classe_da_sigla, load_sample
from tests.tjmg import _decisoes_contract as decisoes_tjmg
from tests.tjmg._helpers import add_sessao


def com_o_metodo() -> list[tuple[str, str]]:
    """Cada ``(sigla, "cjsg" ou "cjpg")`` que o pacote tem."""
    return [
        (sigla, metodo) for sigla in _SCRAPERS for metodo in ("cjsg", "cjpg")
        if callable(getattr(classe_da_sigla(sigla), metodo, None))
    ]


def decisoes_do_tjmg(base: str, sample: str) -> Callable[[], None]:
    """O registro da sessão e da página 1 de uma ``base`` de decisões do TJMG."""
    def registrar() -> None:
        add_sessao()
        decisoes_tjmg.add_pagina(base, 1, sample)

    return registrar


def tse(total: int | None = None) -> None:
    """A página 1 da busca do TSE, com o ``total`` do sample ou outro."""
    pagina = json.loads(load_sample("tse", "cjsg/results_normal_page_01.json"))
    if total is not None:
        pagina["totalRegistros"] = total
    responses.post(re.compile(r"https://sjur-pesquisa-api\.tse\.jus\.br/tse/.*/pesquisa$"), json=pagina)


def cjpg_do_tjto() -> None:
    """A página 1 do ``cjpg`` do TJTO."""
    responses.post(
        TJTO_URL,
        body=load_sample("tjto", "cjpg/results_normal_page_01.html"),
        content_type="text/html; charset=utf-8",
    )
