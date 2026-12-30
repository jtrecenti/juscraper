"""Contratos offline do inteiro teor do TRF2 e do TRF4 (samples ``cjsg/documento_*.html``)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.common.texto import html_para_texto
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    EntradaInvalidaError,
)
from juscraper.courts._eproc.trf_acordao import InteiroTeorIndisponivelError
from tests._baixar_um import baixar_um
from tests._eproc.trf import SIGLAS, adicionar_documento
from tests._helpers import load_sample_bytes

pytestmark = pytest.mark.usefixtures("pausas")

#: Os ids têm 29 ou 30 dígitos, nos dois portais.
ID_29 = "41772111868840738819577561238"
ID_30 = "511797603324656444174255333367"


def _documento(sigla: str, nome: str) -> bytes:
    return load_sample_bytes(sigla, f"cjsg/documento_{nome}.html")


@pytest.mark.parametrize(
    ("sigla", "nome", "id_jurisprudencia"),
    [("trf2", "acordao", ID_30), ("trf4", "acordao", ID_29), ("trf4", "anterior", ID_29)],
)
@responses.activate
def test_documento_e_gravado_como_veio(tmp_path, sigla, nome, id_jurisprudencia):
    adicionar_documento(sigla, id_jurisprudencia, _documento(sigla, nome))
    raspador = jus.scraper(sigla)

    caminho = Path(baixar_um(raspador.baixar_acordaos, tmp_path, id_jurisprudencia=id_jurisprudencia))

    assert caminho == tmp_path / "acordaos" / f"{id_jurisprudencia}.html"
    assert caminho.read_bytes() == _documento(sigla, nome)
    assert "EMENTA" in (html_para_texto(caminho.read_text(encoding="latin-1")) or "").upper()
    assert baixar_um(raspador.baixar_acordaos, tmp_path, id_jurisprudencia=id_jurisprudencia) == str(caminho)
    assert len(responses.calls) == 1


@responses.activate
def test_documento_antigo_sem_texto_levanta_sem_gravar(tmp_path):
    adicionar_documento("trf4", ID_29, _documento("trf4", "sem_texto"))
    with pytest.raises(InteiroTeorIndisponivelError, match="não tem o inteiro teor"):
        baixar_um(jus.scraper("trf4").baixar_acordaos, tmp_path, id_jurisprudencia=ID_29)
    assert not list(tmp_path.rglob("*.html"))


@pytest.mark.parametrize("sigla", SIGLAS)
@responses.activate
def test_pagina_de_erro_levanta_sem_gravar(tmp_path, sigla):
    adicionar_documento(sigla, ID_29, _documento(sigla, "erro"))
    with pytest.raises(PaginaInesperadaError, match=r"não é o inteiro teor\. O portal respondeu"):
        baixar_um(jus.scraper(sigla).baixar_acordaos, tmp_path, id_jurisprudencia=ID_29)
    assert not list(tmp_path.rglob("*.html"))


@pytest.mark.parametrize("valor", ["", None, 4.177e28, "4.177e+28", "123", ID_30 + "1"])
def test_id_fora_da_forma_e_recusado_antes_do_pedido(valor):
    with pytest.raises(EntradaInvalidaError, match="29 ou 30 dígitos"):
        baixar_um(jus.scraper("trf4").baixar_acordaos, id_jurisprudencia=valor)


@responses.activate
def test_lote_segue_depois_de_cada_falha(tmp_path):
    ids = [ID_30, ID_29, "3" * 29, None]
    for codigo, nome in zip(ids, ("acordao", "sem_texto", "erro"), strict=False):
        adicionar_documento("trf4", str(codigo), _documento("trf4", nome))

    with pytest.warns(UserWarning, match="3"):
        df = jus.scraper("trf4").baixar_acordaos(
            pd.DataFrame({"id_jurisprudencia": ids}, dtype=object), diretorio=tmp_path
        )

    assert df["motivo_falha"].tolist() == [
        None, MOTIVO_NAO_ENCONTRADO, MOTIVO_RESPOSTA_INESPERADA, MOTIVO_ENTRADA_INVALIDA,
    ]
    assert df["caminho_acordao"].notna().tolist() == [True, False, False, False]
    assert len(responses.calls) == 3
