"""Regras de entrada do ``cpopg`` e do ``cpopg_download`` do TJSP, no schema.

``id_cnj`` e ``method`` vêm de uma base comum com o ``cposg``, e os testes
deles passam pelos três schemas.

A recusa pelo método público, sem rede, fica em ``test_cpopg_contract.py`` e
``test_cpopg_documentos_contract.py``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from juscraper.courts.tjsp.schemas import InputCPOPGDownloadTJSP, InputCPOPGTJSP, InputCPOSGTJSP

CNJ = "1000149-71.2024.8.26.0346"
TODOS = pytest.mark.parametrize("schema", [InputCPOPGTJSP, InputCPOPGDownloadTJSP, InputCPOSGTJSP])


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        (lambda: CNJ, [CNJ]),
        (lambda: [CNJ, "123"], [CNJ, "123"]),
        (lambda: (CNJ,), [CNJ]),
        (lambda: pd.Series([CNJ]), [CNJ]),
        (lambda: (c for c in [CNJ]), [CNJ]),
    ],
    ids=["texto", "lista", "tupla", "coluna", "gerador"],
)
@TODOS
def test_id_cnj_vira_lista(schema, entrada, esperado):
    """``entrada`` monta o valor a cada caso: o gerador se esgotaria no primeiro schema."""
    assert schema.model_validate({"id_cnj": entrada()}).id_cnj == esperado


@TODOS
def test_id_cnj_nao_confere_os_itens(schema):
    """O item inválido vira linha ``entrada_invalida`` no download; o schema guarda a célula vazia como ``None``."""
    itens = ["123", None, float("nan"), "", np.int64(123)]

    assert schema.model_validate({"id_cnj": itens}).id_cnj == ["123", None, None, None, np.int64(123)]


@pytest.mark.parametrize(
    "id_cnj",
    [123, None, b"123", pd.DataFrame({"id_cnj": [CNJ]}), {"id_cnj": CNJ}],
    ids=["numero", "none", "bytes", "tabela", "dicionario"],
)
@TODOS
def test_id_cnj_que_nao_e_colecao_de_cnjs_levanta_type_error(schema, id_cnj):
    with pytest.raises(TypeError, match="id_cnj deve ser um número CNJ ou uma coleção"):
        schema.model_validate({"id_cnj": id_cnj})


@TODOS
@pytest.mark.parametrize(
    ("method", "mensagem"), [("api", "method='api' foi removido"), ("outro", "Input should be 'html'")],
)
def test_method_so_html(schema, method, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        schema(id_cnj=CNJ, method=method)


@pytest.mark.parametrize(
    ("schema", "extra"), [(InputCPOPGTJSP, {"diretorio": "pdfs"}), (InputCPOPGDownloadTJSP, {})],
)
def test_download_pecas_exige_baixar_movimentacoes(schema, extra):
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
