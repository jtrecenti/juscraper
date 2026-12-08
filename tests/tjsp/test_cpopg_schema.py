"""Regras de entrada do ``cpopg`` e do ``cpopg_download`` do TJSP, no schema.

A recusa pelo método público, sem rede, fica em ``test_cpopg_contract.py`` e
``test_cpopg_documentos_contract.py``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from juscraper.courts.tjsp.schemas import InputCPOPGDownloadTJSP, InputCPOPGTJSP

CNJ = "1000149-71.2024.8.26.0346"


@pytest.mark.parametrize(
    ("id_cnj", "esperado"),
    [
        (CNJ, [CNJ]),
        ([CNJ, "123"], [CNJ, "123"]),
        ((CNJ,), [CNJ]),
        (pd.Series([CNJ]), [CNJ]),
        ((c for c in [CNJ]), [CNJ]),
    ],
    ids=["texto", "lista", "tupla", "coluna", "gerador"],
)
def test_id_cnj_vira_lista(id_cnj, esperado):
    assert InputCPOPGTJSP(id_cnj=id_cnj).id_cnj == esperado


def test_id_cnj_nao_confere_os_itens():
    """O item inválido vira linha ``entrada_invalida`` no download; o schema não recusa o lote."""
    itens = ["123", None, float("nan"), np.int64(123)]

    assert InputCPOPGTJSP.model_validate({"id_cnj": itens}).id_cnj == itens


@pytest.mark.parametrize(
    "id_cnj",
    [123, None, b"123", pd.DataFrame({"id_cnj": [CNJ]}), {"id_cnj": CNJ}],
    ids=["numero", "none", "bytes", "tabela", "dicionario"],
)
def test_id_cnj_que_nao_e_colecao_de_cnjs_levanta_type_error(id_cnj):
    with pytest.raises(TypeError, match="id_cnj deve ser um número CNJ ou uma coleção"):
        InputCPOPGTJSP.model_validate({"id_cnj": id_cnj})


@pytest.mark.parametrize("schema", [InputCPOPGTJSP, InputCPOPGDownloadTJSP])
@pytest.mark.parametrize(
    ("method", "mensagem"), [("api", "method='api' foi removido"), ("outro", "Input should be 'html'")],
)
def test_method_so_html(schema, method, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        schema(id_cnj=CNJ, method=method)


@pytest.mark.parametrize("schema", [InputCPOPGTJSP, InputCPOPGDownloadTJSP])
def test_download_pecas_exige_baixar_movimentacoes(schema):
    extra = {"diretorio": "pdfs"} if schema is InputCPOPGTJSP else {}

    with pytest.raises(ValidationError, match="exige baixar_movimentacoes=True"):
        schema(id_cnj=CNJ, baixar_movimentacoes=False, download_pecas=True, **extra)


@pytest.mark.parametrize(
    "kwargs", [{"download_pecas": True}, {"diretorio": "pdfs"}], ids=["sem_diretorio", "sem_download_pecas"],
)
def test_cpopg_download_pecas_e_diretorio_andam_juntos(kwargs):
    with pytest.raises(ValidationError, match="exige diretorio"):
        InputCPOPGTJSP(id_cnj=[CNJ], **kwargs)


def test_cpopg_download_aceita_download_pecas_sem_diretorio():
    """No ``_download``, ``diretorio`` só troca a pasta, e o PDF fica nela."""
    inp = InputCPOPGDownloadTJSP(id_cnj=[CNJ], download_pecas=True)

    assert inp.download_pecas


@pytest.mark.parametrize(
    "kwargs",
    [{}, {"download_pecas": True, "diretorio": "pdfs"}, {"baixar_movimentacoes": False}],
    ids=["padrao", "pecas_com_diretorio", "sem_movimentacoes"],
)
def test_cpopg_aceita_combinacoes_validas(kwargs):
    InputCPOPGTJSP(id_cnj=[CNJ], **kwargs)
