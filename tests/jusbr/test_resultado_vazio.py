"""Contratos do resultado sem linha no JusBR: o DataFrame vazio mantém as colunas.

Quem encadeia ``download_documents(cpopg(cnjs))["texto"]`` não pode receber
``KeyError`` quando nenhum processo tem documento.
"""
from __future__ import annotations

import pandas as pd
import pytest
import responses

from tests._helpers import load_sample
from tests.jusbr._raspador import CNJ_1 as CNJ
from tests.jusbr._raspador import TEXT_URL, UUID_TEXT_1, raspador_autenticado


def _base_df(documentos: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{
        "processo": CNJ,
        "numeroProcesso": CNJ,
        "detalhes": {"dadosBasicos": {"documentos": documentos}},
    }])


@responses.activate
def test_download_sem_documento_tem_as_colunas_da_saida_com_documento():
    responses.add(
        responses.GET,
        f"{TEXT_URL}/{CNJ}/documentos/{UUID_TEXT_1}/texto",
        body=load_sample("jusbr", "documents/text_typical.txt"),
        status=200,
    )
    documento = {
        "idDocumento": "doc-1",
        "arquivo": {"id": "arquivo-1"},
        "hrefTexto": f"/processos/{CNJ}/documentos/{UUID_TEXT_1}/texto",
    }
    s = raspador_autenticado()

    cheio = s.download_documents(_base_df([documento]))
    vazios = [
        s.download_documents(pd.DataFrame()),
        s.download_documents(_base_df([])),
        s.download_documents(_base_df([documento]), max_docs_per_process=0),
    ]

    # A saída com documento traz as colunas fixas na mesma ordem da saída
    # vazia (inclusive ``idCodex`` e ``sequencia``, ausentes do documento) e,
    # depois, as do metadado da peça (``arquivo``, aqui), que sem documento
    # não existem.
    for vazio in vazios:
        assert vazio.empty
        assert cheio.columns.tolist() == [*vazio.columns, "arquivo"]
        assert "texto" in vazio.columns


@pytest.mark.parametrize("id_cnj", [[], "0000000-00.0000.0.00.0000"])
def test_cpopg_sem_linha_tem_as_colunas_de_toda_linha(id_cnj, mocker):
    if id_cnj:
        # A listagem traz um item sem ``numeroProcesso``, que é pulado.
        mocker.patch(
            "juscraper.aggregators.jusbr.client.fetch_process_list",
            return_value={"content": [{"semNumero": True}]},
        )

    df = raspador_autenticado().cpopg(id_cnj)

    assert df.empty
    assert df.columns.tolist() == ["processo", "motivo_falha"]
