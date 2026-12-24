"""Linhas inteiras de ``movimentacoes_parse`` do STM, com os valores dos samples reais."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import MOTIVO_BLOQUEIO_ANTI_BOT
from juscraper.courts.stm.movimentacoes_parse import ConsultaDeMovimentacoes
from tests._helpers import load_sample
from tests.stm._movimentacoes_contract import COMPLEMENTO_E_DOCUMENTO


def _tabela(*consultas: ConsultaDeMovimentacoes) -> pd.DataFrame:
    return jus.scraper("stm").movimentacoes_parse(list(consultas))


def _linha(df: pd.DataFrame, i: int) -> dict[str, object]:
    return {str(coluna): None if pd.isna(valor) else valor for coluna, valor in df.iloc[i].items()}


def test_movimentacoes_saem_com_as_linhas_inteiras_e_os_tipos_das_colunas():
    """Complemento com ``<br/>`` vira fim de linha; o link e as células vazias saem como valor do Python."""
    html = load_sample("stm", "movimentacoes/complemento_e_documento.html")
    df = _tabela(
        ConsultaDeMovimentacoes(COMPLEMENTO_E_DOCUMENTO, html, None),
        ConsultaDeMovimentacoes("vazio", "", None),
        ConsultaDeMovimentacoes("bloqueado", None, MOTIVO_BLOQUEIO_ANTI_BOT),
    )

    assert [str(df["ordem"].dtype), str(df["vazio"].dtype)] == ["Int64", "bool"]
    base = {"id_processo": COMPLEMENTO_E_DOCUMENTO, "vazio": False, "motivo_falha": None}
    assert _linha(df, 0) == base | {
        "ordem": 1,
        "data": date(2016, 8, 15),
        "data_hora": pd.Timestamp("2016-08-15 15:57:52"),
        "descricao": "RECEBIMENTO PELO ARQUIVO (AUTOS FINDOS - ENCERRAMENTO)",
        "complemento": "Caixa nº257 DES.",
        "url_documento": None,
    }
    assert _linha(df, 9) == base | {
        "ordem": 10,
        "data": date(2016, 6, 29),
        "data_hora": pd.Timestamp("2016-06-29 13:30:35"),
        "descricao": "DESPACHO - MERO EXPEDIENTE (DESPACHO DO JUIZ-AUDITOR)",
        "complemento": "Junte-se. \nComunique-se a Defesa do desertor acerca do exposto no Ofício nº "
        "108/Sect-J/BGP, de 22 de junho e 2016, do Batalhão de Guarda Presidencial.",
        "url_documento": None,
    }
    assert _linha(df, 15) == base | {
        "ordem": 16,
        "data": date(2016, 6, 7),
        "data_hora": pd.Timestamp("2016-06-07 10:43:53"),
        "descricao": "JULGAMENTO - SEM RESOLUÇÃO DE MÉRITO (JULGAMENTO - SEM RESOLUÇÃO DE MÉRITO)",
        "complemento": "CPJ Ex em 07/06/16, à unanimidade de votos, com fulcro no art. 485, inciso IV da Lei nº 13.105 "
        "de 16/03/15 do CPC, decidiu Julgar Extinto o Processo sem Resolução do Mérito, determinando, em "
        "consequência, o arquivamento dos autos.",
        "url_documento": "http://www2.stm.jus.br/upload/sam/acao_penal/movimentacao_20160608182713.PDF",
    }
    # A última movimentação não tem complemento: a célula é ``None``, e não ``NaN``.
    assert df["complemento"].iloc[47] is None
    assert df["url_documento"].iloc[47] is None
    vazias = {
        "ordem": None, "data": None, "data_hora": None, "descricao": None, "complemento": None, "url_documento": None
    }
    assert _linha(df, 48) == {"id_processo": "vazio", "vazio": True, "motivo_falha": None} | vazias
    assert _linha(df, 49) == {
        "id_processo": "bloqueado", "vazio": False, "motivo_falha": MOTIVO_BLOQUEIO_ANTI_BOT
    } | vazias
    # ``_linha`` lê o NaN como ``None``; nas colunas de texto, as linhas sem movimentação guardam o próprio ``None``.
    assert [df[coluna].iloc[48:].tolist() for coluna in ("descricao", "complemento", "url_documento")] == [
        [None, None]
    ] * 3
    assert df["motivo_falha"].iloc[0] is None


def test_trecho_fora_da_forma_levanta_com_o_processo_e_a_etapa():
    """A página do cjsg no lugar do fragmento não vira movimentação: o erro diz o processo e a etapa."""
    pagina = load_sample("stm", "cjsg/no_results.html")

    with pytest.raises(PaginaInesperadaError, match="do processo abc123 não tem a forma") as erro:
        _tabela(ConsultaDeMovimentacoes("abc123", pagina, None))

    assert (erro.value.tribunal, erro.value.etapa) == ("STM", "movimentações")
