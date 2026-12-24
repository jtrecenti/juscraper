"""O que outros testes usam de ``test_sessoes_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import json
from typing import Any

import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher

from juscraper.courts.stm.listar_sessoes_parse import EPROC_URL
from juscraper.courts.stm.sessoes_download import ACAO_PAUTA, ACAO_SESSOES, build_pauta_data, build_sessoes_data
from tests._helpers import load_sample

SESSAO_GRANDE = "721758561837668016358601900343"
OUTRA_SESSAO = "721701701302627142916357521426"


def amostra_json(caminho: str) -> dict[str, Any]:
    pagina: dict[str, Any] = json.loads(load_sample("stm", caminho))
    return pagina


def _form(dados: dict[str, Any]) -> dict[str, str]:
    return {chave: str(valor) for chave, valor in dados.items()}


def _add(acao: str, dados: dict[str, Any], corpo: dict | str | Exception) -> None:
    """Registra a resposta do eproc ao formulário ``dados`` da ``acao``."""
    responses.add(
        responses.POST,
        EPROC_URL,
        body=corpo if isinstance(corpo, (str, Exception)) else json.dumps(corpo),
        content_type="application/json" if isinstance(corpo, dict) else "application/xml; charset=iso-8859-1",
        # O matcher do ``responses`` lê o corpo sem os campos vazios; ``_forms`` os confere.
        match=[
            query_param_matcher({"acao": acao}),
            urlencoded_params_matcher({chave: valor for chave, valor in _form(dados).items() if valor}),
        ],
    )


def add_sessoes(pagina: int, corpo: dict | str | Exception, inicio: str | None = None, fim: str | None = None) -> None:
    _add(ACAO_SESSOES, build_sessoes_data(pagina, inicio, fim), corpo)


def add_pauta(id_sessao: str, inicio: int, corpo: dict | str | Exception) -> None:
    _add(ACAO_PAUTA, build_pauta_data(id_sessao, inicio), corpo)
