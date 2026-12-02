"""Regras do schema ``InputDownloadDocumentsPdpj``.

A recusa pelo método público, sem rede, fica em ``test_pdpj_download_documents.py``.
"""
from __future__ import annotations

import pandas as pd
import pytest
from pydantic import ValidationError

from juscraper.aggregators.pdpj.schemas import InputDownloadDocumentsPdpj

_DOCUMENTOS = pd.DataFrame([{"processo": "1", "id_documento": "abc"}])


def test_sem_texto_nem_binario_e_recusado():
    with pytest.raises(ValidationError, match="Pelo menos um de 'with_text' ou 'with_binary'"):
        InputDownloadDocumentsPdpj(base_df=_DOCUMENTOS, with_text=False, with_binary=False)


@pytest.mark.parametrize(("texto", "binario"), [(True, False), (False, True), (True, True)])
def test_algum_conteudo_passa(texto, binario):
    InputDownloadDocumentsPdpj(base_df=_DOCUMENTOS, with_text=texto, with_binary=binario)


def test_base_df_sem_id_documento_nem_detalhes_e_recusado():
    with pytest.raises(ValidationError, match="base_df precisa ter coluna 'id_documento'"):
        InputDownloadDocumentsPdpj(base_df=pd.DataFrame([{"processo": "1", "outra_coluna": 1}]))


@pytest.mark.parametrize(
    "base_df",
    [_DOCUMENTOS, pd.DataFrame([{"processo": "1", "detalhes": {}}]), pd.DataFrame(), pd.DataFrame(columns=["x"])],
    ids=["documentos", "cpopg", "vazio", "vazio-com-outra-coluna"],
)
def test_base_df_de_documentos_cpopg_ou_vazio_passa(base_df):
    InputDownloadDocumentsPdpj(base_df=base_df)
