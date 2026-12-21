"""O número de processo inválido numa consulta: solto levanta, na coleção vira linha ``entrada_invalida`` sem pedido.

Regra em ``docs/_dev/schemas.md`` > **Números de processo nas consultas**. O
schema de cada campo fica em ``tests/schemas/test_numeros_de_processo.py``;
aqui, o método público de cada consulta, sem rede (``responses`` sem resposta
registrada: um pedido sairia como falha de conexão e apareceria em
``responses.calls``). O TJMG, o JusBR e o DataJud têm o seu nos testes deles.

Antes, a lista com o item inválido ia à consulta nos TRFs (linha
``resposta_inesperada``, e, no TRF5 e no TJPE, o pedido do formulário), no
PDPJ (pedido a ``/processos/``) e no JusBR, e o número solto inválido do eSAJ
virava linha ``entrada_invalida``.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable
from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from tests.pdpj._raspador import _mk_scraper as _pdpj

_INVALIDOS = ["123", None, "", float("nan"), "0000000-00.0000.0.00.0000x"]
#: A coluna do número nas linhas: a célula vazia sai ``None``.
_NA_LINHA = ["123", None, None, None, "0000000-00.0000.0.00.0000x"]


def _raspador(sigla: str) -> Any:
    return _pdpj() if sigla == "pdpj" else jus.scraper(sigla, sleep_time=0)


#: ``(sigla, método, coluna do número na tabela)`` das consultas com uma linha por número.
CONSULTAS = [
    ("trf1", "cpopg", "id_cnj"),
    ("trf1", "cposg", "id_cnj"),
    ("trf3", "cpopg", "id_cnj"),
    ("trf3", "cposg", "id_cnj"),
    ("trf5", "cpopg", "id_cnj"),
    ("tjpe", "cpopg", "id_cnj"),
    ("trf6", "cpopg", "id_cnj"),
    ("pdpj", "cpopg", "processo"),
    ("pdpj", "existe", "processo"),
    ("pdpj", "documentos", "processo"),
    ("pdpj", "movimentos", "processo"),
    ("pdpj", "partes", "processo"),
]

#: Consultas em que só o número solto mudou: a coleção já fazia do inválido a linha ``entrada_invalida``.
SO_O_SOLTO = [("tjsp", "cpopg"), ("tjsp", "cposg"), ("tjac", "cpopg"), ("tjce", "cpopg")]


def _ids(casos: list[tuple[str, str]]) -> list[str]:
    return [f"{sigla}.{metodo}" for sigla, metodo in casos]


#: ``(sigla, método)`` de todas as consultas, para o número solto.
SOLTOS = [(sigla, metodo) for sigla, metodo, _coluna in CONSULTAS] + SO_O_SOLTO


@responses.activate
@pytest.mark.parametrize(("sigla", "metodo", "coluna"), CONSULTAS, ids=_ids([c[:2] for c in CONSULTAS]))
def test_item_invalido_da_colecao_vira_entrada_invalida_sem_pedido(sigla: str, metodo: str, coluna: str):
    consultar: Callable[..., pd.DataFrame] = getattr(_raspador(sigla), metodo)

    with pytest.warns(UserWarning, match="entrada_invalida"):
        df = consultar(_INVALIDOS)

    assert len(responses.calls) == 0
    assert df["motivo_falha"].tolist() == ["entrada_invalida"] * len(_INVALIDOS)
    assert df[coluna].tolist() == _NA_LINHA


@responses.activate
@pytest.mark.parametrize(("sigla", "metodo"), SOLTOS, ids=_ids(SOLTOS))
@pytest.mark.parametrize("numero", ["123", "", " ", "0000000-00.0000.0.00.0000x"])
def test_numero_solto_invalido_levanta_sem_pedido(sigla: str, metodo: str, numero: str):
    consultar = getattr(_raspador(sigla), metodo)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(ValidationError, match="número de processo inválido"):
            consultar(numero)
    assert len(responses.calls) == 0
