"""Integração ao vivo do ``cpopg`` do TJPE.

Marcado ``integration`` e fora do default; rode com ``pytest -m integration``.
O AWS WAF do TJPE desafia de forma intermitente: sem o Playwright instalado
(extra ``juscraper[navegador]``), o teste passa enquanto o WAF deixa a sessão
passar e levanta ``ExtraAusenteError`` quando desafia. Desafio repetido depois da
renovação do cookie vira linha ``bloqueio_anti_bot`` com ``UserWarning``,
que o marker ``anti_bot`` converte em xfail.
"""
from __future__ import annotations

import pandas as pd
import pytest

import juscraper as jus

pytestmark = pytest.mark.anti_bot

# Execução cível pública da capital, com documentos visíveis sem login.
_PUBLICO_CNJ = "00963022520218172001"


@pytest.mark.integration
def test_cpopg_traz_processo_publico_com_documentos(tmp_path) -> None:
    scraper = jus.scraper("tjpe")
    df = scraper.cpopg(_PUBLICO_CNJ, download_pecas=True, diretorio=str(tmp_path))
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    row = df.iloc[0]
    assert row["processo"] == "0096302-25.2021.8.17.2001"
    assert row["classe"]
    assert isinstance(row["documentos"], list)
    assert row["documentos"]
    assert row["pecas"], "nenhuma peça pública baixada"


@pytest.mark.integration
def test_cpopg_download_e_parse_em_duas_etapas() -> None:
    scraper = jus.scraper("tjpe")
    htmls = scraper.cpopg_download(_PUBLICO_CNJ)
    assert len(htmls) == 1
    assert htmls[0]
    df = scraper.cpopg_parse(htmls, [_PUBLICO_CNJ])
    assert df.iloc[0]["processo"] == "0096302-25.2021.8.17.2001"
    assert "motivo_falha" not in df.columns


# Execução fiscal arquivada com 16 movimentações (``PAGINATED_CNJ`` do script de captura).
_PAGINADO_CNJ = "00450700820208172001"


@pytest.mark.integration
def test_cpopg_junta_as_paginas_do_paginador_das_movimentacoes() -> None:
    """Mais de 15 movimentações: o detalhe traz 15 e o paginador, as demais, até a distribuição."""
    df = jus.scraper("tjpe").cpopg(_PAGINADO_CNJ)
    row = df.iloc[0]
    assert row["motivo_falha"] is None
    movimentacoes = row["movimentacoes"]
    assert len(movimentacoes) > 15
    # A movimentação mais antiga só vem na última página do paginador.
    assert movimentacoes[-1]["descricao"] == "Distribuído por sorteio"


@pytest.mark.integration
def test_vinculos_liga_a_execucao_e_os_embargos_nos_dois_sentidos() -> None:
    execucao, embargos = "0000700-22.2024.8.17.3320", "0000001-94.2025.8.17.3320"
    df = jus.scraper("tjpe", sleep_time=3).vinculos([execucao, embargos])
    vinculos = set(df[["id_cnj", "sentido", "processo_vinculado"]].itertuples(index=False, name=None))
    assert {(execucao, "derivado", embargos), (embargos, "principal", execucao)} <= vinculos
