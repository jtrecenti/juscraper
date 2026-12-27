"""O download em lote sobre a tabela do cjsg/cjpg valida a entrada pelo schema antes do primeiro pedido.

Vale com ou sem ``retomada``: ``baixar_acordaos`` e ``baixar_acordaos_por_processo``
(``InputBaixarAcordaosEsaj``), ``baixar_sentencas`` (``InputBaixarSentencasEsaj``)
e o ``baixar_inteiros_teores`` do STM (``InputBaixarInteirosTeoresSTM``). Antes,
o schema só era montado com ``retomada``: a tabela que não é ``DataFrame``
levantava ``AttributeError`` ao ler as colunas, e ``diretorio`` como ``Path``
passava sem ``retomada`` e era recusado com ela. Os casos saem do registro,
como em ``test_lote_tabela_vazia.py``; o TSE, cuja entrada é também uma
lista de códigos, fica em ``tests/tse/test_inteiro_teor_schema.py``.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts._eproc.trf_schemas import InputBaixarAcordaosEprocTRF
from juscraper.courts._esaj.schemas import InputBaixarAcordaosEsaj, InputBaixarSentencasEsaj
from juscraper.courts.stm.schemas import InputBaixarInteirosTeoresSTM
from juscraper.courts.tjba.schemas import InputBaixarAcordaosTJBA
from juscraper.courts.tjgo.schemas import InputBaixarAcordaosTJGO
from juscraper.courts.tjmg.schemas import InputBaixarAcordaosTJMG, InputBaixarSentencasTJMG
from juscraper.courts.tjpb.schemas import InputBaixarAcordaosTJPB
from juscraper.courts.tjpi.schemas import InputBaixarAcordaosTJPI
from juscraper.courts.tjpr.schemas import InputBaixarAcordaosTJPR
from juscraper.courts.tjrj.schemas import InputBaixarAcordaosTJRJ
from juscraper.courts.tjsc.schemas import InputBaixarAcordaosTJSC
from juscraper.courts.tjto.schemas import InputBaixarAcordaosTJTO
from juscraper.courts.trf3.cjsg_schemas import InputBaixarAcordaosTRF3
from juscraper.schemas.lote import InputBaixarDoCjsgBase
from tests.schemas._registro import INPUT_SCHEMAS, OUTPUT_SCHEMAS, lote_do_endpoint, raspadores, resolve

CASOS = sorted(
    (sigla, endpoint, lote.origem, (*lote.colunas, *lote.opcionais))
    for sigla, endpoint in OUTPUT_SCHEMAS
    if (lote := lote_do_endpoint(raspadores()[sigla], endpoint)) and lote.origem in ("cjsg", "cjpg")
)
IDS = [f"{sigla}-{endpoint}" for sigla, endpoint, _, _ in CASOS]


SCHEMAS = pytest.mark.parametrize(
    ("schema", "tabela"),
    [
        (InputBaixarAcordaosEsaj, "cjsg"),
        (InputBaixarSentencasEsaj, "cjpg"),
        (InputBaixarInteirosTeoresSTM, "cjsg"),
        (InputBaixarAcordaosTJGO, "cjsg"),
        (InputBaixarAcordaosTJRJ, "cjsg"),
        (InputBaixarAcordaosTJSC, "cjsg"),
        (InputBaixarAcordaosTJTO, "cjsg"),
        (InputBaixarAcordaosTJPR, "cjsg"),
        (InputBaixarAcordaosTJMG, "cjsg"),
        (InputBaixarSentencasTJMG, "cjpg"),
        (InputBaixarAcordaosTRF3, "cjsg"),
        (InputBaixarAcordaosTJBA, "cjsg"),
        (InputBaixarAcordaosTJPB, "cjsg"),
        (InputBaixarAcordaosTJPI, "cjsg"),
        (InputBaixarAcordaosEprocTRF, "cjsg"),
    ],
    ids=[
        "esaj-acordaos", "esaj-sentencas", "stm-inteiros-teores", "tjgo-acordaos", "tjrj-acordaos",
        "tjsc-acordaos", "tjto-acordaos",
        "tjpr-acordaos", "tjmg-acordaos", "tjmg-sentencas", "trf3-acordaos", "tjba-acordaos", "tjpb-acordaos",
        "tjpi-acordaos", "eproc-trf-acordaos",
    ],
)


def test_schemas_cobrem_os_casos():
    assert {INPUT_SCHEMAS[sigla, endpoint] for sigla, endpoint, _, _ in CASOS} == {
        (schema.__module__, schema.__name__)
        for schema in (
            InputBaixarAcordaosEsaj,
            InputBaixarSentencasEsaj,
            InputBaixarInteirosTeoresSTM,
            InputBaixarAcordaosTJBA,
            InputBaixarAcordaosTJMG,
            InputBaixarSentencasTJMG,
            InputBaixarAcordaosTJPB,
            InputBaixarAcordaosTJPI,
            InputBaixarAcordaosTJPR,
            InputBaixarAcordaosTJGO,
            InputBaixarAcordaosTJRJ,
            InputBaixarAcordaosTJSC,
            InputBaixarAcordaosTJTO,
            InputBaixarAcordaosTRF3,
            InputBaixarAcordaosEprocTRF,
        )
    }


def test_schema_do_lote_sobre_o_cjsg_herda_a_base():
    sobre_o_cjsg = [INPUT_SCHEMAS[sigla, endpoint] for sigla, endpoint, origem, _ in CASOS if origem == "cjsg"]
    assert [entrada for entrada in sobre_o_cjsg if not issubclass(resolve(*entrada), InputBaixarDoCjsgBase)] == []


@SCHEMAS
def test_schema_recusa_tabela_que_nao_e_dataframe(schema, tabela):
    with pytest.raises(ValidationError, match=tabela):
        schema(**{tabela: [{"coluna": "1"}]})


@SCHEMAS
@pytest.mark.parametrize("diretorio", [None, "pdfs", Path("pdfs")])
def test_schema_aceita_diretorio_texto_ou_path(schema, tabela, diretorio, tmp_path):
    assert schema(**{tabela: pd.DataFrame()}, diretorio=diretorio, retomada=tmp_path).diretorio == diretorio


@SCHEMAS
def test_schema_recusa_diretorio_de_outro_tipo(schema, tabela):
    with pytest.raises(ValidationError, match="diretorio"):
        schema(**{tabela: pd.DataFrame()}, diretorio=5)


def _metodo(sigla, endpoint):
    return getattr(jus.scraper(sigla, sleep_time=0), endpoint)


@pytest.mark.parametrize(("sigla", "endpoint", "tabela", "colunas"), CASOS, ids=IDS)
@responses.activate
def test_tabela_que_nao_e_dataframe_e_recusada_sem_pedido(sigla, endpoint, tabela, colunas):
    with pytest.raises(ValidationError, match=tabela):
        _metodo(sigla, endpoint)([dict.fromkeys(colunas, "1")])

    assert len(responses.calls) == 0


@pytest.mark.parametrize(("sigla", "endpoint", "tabela", "colunas"), CASOS, ids=IDS)
@responses.activate
def test_diretorio_de_outro_tipo_e_recusado_sem_pedido(sigla, endpoint, tabela, colunas):
    with pytest.raises(ValidationError, match="diretorio"):
        _metodo(sigla, endpoint)(**{tabela: pd.DataFrame([dict.fromkeys(colunas, "1")])}, diretorio=5)

    assert len(responses.calls) == 0


@pytest.mark.parametrize(("sigla", "endpoint", "tabela", "colunas"), CASOS, ids=IDS)
@responses.activate
def test_diretorio_path_com_retomada_e_aceito(sigla, endpoint, tabela, colunas, tmp_path):
    # A linha vazia sai ``entrada_invalida`` sem pedido.
    entrada = pd.DataFrame([dict.fromkeys(colunas, np.nan)])

    with pytest.warns(UserWarning, match="entrada_invalida"):
        resultado = _metodo(sigla, endpoint)(
            **{tabela: entrada}, diretorio=tmp_path, retomada=tmp_path / "pasta"
        )

    assert resultado["motivo_falha"].tolist() == ["entrada_invalida"]
    assert len(responses.calls) == 0
