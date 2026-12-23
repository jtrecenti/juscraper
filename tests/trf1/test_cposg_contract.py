"""Contratos offline do ``TRF1Scraper.cposg`` (consulta pública de 2º grau, API JSON).

Mesma API do 1º grau, em ``pje2g-consultapublica.trf1.jus.br``, também sem
``x-pagina-origem`` (os matchers de :mod:`tests._pje_api` conferem a
ausência). Os samples vêm de ``tests/fixtures/capture/trf1.py``. O fluxo é o
da família :mod:`juscraper.courts._pje_api`, coberto em detalhe pelos
contratos do TRF3; aqui ficam a ligação do 2º grau do TRF1 (raiz, TLS de
navegador só nele, desafio do Cloudflare) e as colunas com respostas reais.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BloqueioAntiBotWarning, BotChallengeBlockedError, ExtraAusenteError
from juscraper.core.tls import TLSNavegadorAdapter
from juscraper.courts._pje_api.download import (
    RECURSOS_PAGINADOS,
    busca_url,
    documento_download_url,
    guarda_anti_bot,
)
from juscraper.courts._pje_api.parse import COLUNAS_DETALHE
from juscraper.courts.trf1.client import API_URL_1G, API_URL_2G, APLICACAO_2G
from juscraper.courts.trf1.schemas import OutputCposgTRF1
from tests import _pje_api
from tests._helpers import assert_unknown_kwarg_raises, resposta_falsa, urls_enviadas
from tests.trf1._cposg_contract import CNJ_APELACAO, SAMPLES

CNJ_AGRAVO = "10459070520264010000"
CNJ_SO_NO_1G = "10030632720234013304"

# Corpo do desafio do Cloudflare que o 2º grau devolveu ao ``requests`` em 02/12/2026 (recortado).
_DESAFIO_CLOUDFLARE = (
    b'<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>'
    b"</head><body></body></html>"
)


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    """Zera as esperas de paginação e de backoff do retry."""
    mocker.patch("time.sleep")


def _itens(cenario: str, recurso: str) -> list[dict[str, Any]]:
    return _pje_api.itens_do_cenario(SAMPLES, cenario, recurso)


@responses.activate
def test_cposg_traz_apelacao_com_turma_e_todas_as_paginas() -> None:
    """Apelação com 34 movimentações em 3 páginas; ``orgao_julgador_colegiado`` traz a turma."""
    paginas = _pje_api.registrar_processo(APLICACAO_2G, SAMPLES, "normal")
    df = jus.scraper("trf1", sleep_time=0).cposg("1008828-35.2021.4.01.3502")

    assert len(df) == 1
    assert df.columns[0] == "id_cnj"
    assert df.columns[-1] == "motivo_falha"
    row = df.iloc[0]
    assert row["id_cnj"] == CNJ_APELACAO
    assert row["motivo_falha"] is None
    assert row["processo"] == "1008828-35.2021.4.01.3502"
    assert row["classe"] == "APELAÇÃO CÍVEL (198)"
    assert row["orgao_julgador_colegiado"] == "5ª Turma"
    assert row["orgao_julgador"] == "Gab. 15 - DESEMBARGADOR FEDERAL ALEXANDRE VASCONCELOS"
    assert row["data_distribuicao"] == date(2023, 11, 29)
    assert row["jurisdicao"] == "Tribunal Regional Federal da 1ª Região"
    assert row["polo_ativo"][0]["tipo"] == "APELANTE"
    assert len(row["movimentacoes"]) == 34 == len(_itens("normal", "movimentacoes"))
    assert len(row["documentos"]) == 12
    OutputCposgTRF1.model_validate(row.to_dict())
    assert len(responses.calls) == 2 + paginas
    assert all(url.startswith(API_URL_2G + "/v1/processos") for url in urls_enviadas())


@responses.activate
def test_cposg_pagina_unica() -> None:
    """Agravo de instrumento com cada recurso numa página só."""
    paginas = _pje_api.registrar_processo(APLICACAO_2G, SAMPLES, "pagina_unica")
    df = jus.scraper("trf1", sleep_time=0).cposg(CNJ_AGRAVO)

    row = df.iloc[0]
    assert row["processo"] == "1045907-05.2026.4.01.0000"
    assert row["classe"] == "AGRAVO DE INSTRUMENTO (202)"
    assert row["orgao_julgador_colegiado"] == "6ª Turma"
    assert row["polo_ativo"][0]["tipo"] == "AGRAVANTE"
    assert len(row["movimentacoes"]) == 11
    assert len(row["documentos"]) == 1
    assert row["outros_interessados"] == []
    OutputCposgTRF1.model_validate(row.to_dict())
    assert paginas == len(RECURSOS_PAGINADOS)
    assert len(responses.calls) == 2 + paginas


@responses.activate
def test_cposg_sem_resultado_no_2o_grau_mantem_colunas() -> None:
    """Processo sem recurso no tribunal vira linha só com ``id_cnj``, sem motivo, sem tocar o 1º grau."""
    _pje_api.registrar_busca(APLICACAO_2G, SAMPLES, "sem_resultado", "1003063-27.2023.4.01.3304")
    df = jus.scraper("trf1", sleep_time=0).cposg(CNJ_SO_NO_1G)

    assert list(df.columns) == ["id_cnj", *COLUNAS_DETALHE, "motivo_falha"]
    assert df.iloc[0]["id_cnj"] == CNJ_SO_NO_1G
    assert df.iloc[0]["motivo_falha"] is None
    assert df.iloc[0][list(COLUNAS_DETALHE)].isna().all()
    assert not any(url.startswith(API_URL_1G) for url in urls_enviadas())


@responses.activate
def test_cposg_download_e_parse_igualam_o_cposg() -> None:
    """O fluxo em duas etapas devolve os dicionários da API e o mesmo DataFrame, sem ``motivo_falha``."""
    _pje_api.registrar_processo(APLICACAO_2G, SAMPLES, "normal")
    scraper = jus.scraper("trf1", sleep_time=0)
    brutos = scraper.cposg_download(CNJ_APELACAO)
    assert brutos[0] is not None
    assert set(brutos[0]) == {"busca", "dados", *RECURSOS_PAGINADOS}

    df = scraper.cposg_parse(brutos, [CNJ_APELACAO])
    assert "motivo_falha" not in df.columns
    assert df.iloc[0]["orgao_julgador_colegiado"] == "5ª Turma"


def test_cposg_rejeita_kwarg_desconhecido() -> None:
    """Kwarg desconhecido vira ``TypeError`` com o nome do método, antes de qualquer requisição."""
    assert_unknown_kwarg_raises(jus.scraper("trf1").cposg, "grau", CNJ_APELACAO)


def test_cposg_download_recusa_download_pecas() -> None:
    """``cposg_download`` não baixa peças: ``download_pecas=True`` levanta ``TypeError``."""
    with pytest.raises(TypeError, match="cposg_download"):
        jus.scraper("trf1").cposg_download(CNJ_APELACAO, download_pecas=True)


@responses.activate
def test_cposg_download_pecas_pede_o_pdf_ao_2o_grau(tmp_path) -> None:
    """As peças do ``cposg`` saem da rota de download do 2º grau."""
    _pje_api.registrar_processo(APLICACAO_2G, SAMPLES, "pagina_unica")
    id_documento = _itens("pagina_unica", "documentos")[0]["id"]
    responses.add(
        responses.GET,
        documento_download_url(API_URL_2G, id_documento),
        body=b"%PDF-1.4 peca",
        content_type="application/pdf",
    )

    df = jus.scraper("trf1", sleep_time=0).cposg(CNJ_AGRAVO, download_pecas=True, diretorio=tmp_path)

    row = df.iloc[0]
    assert row["pecas_falhas"] == []
    assert row["pecas"] == [str(tmp_path / CNJ_AGRAVO / f"{id_documento}.pdf")]
    assert Path(row["pecas"][0]).read_bytes() == b"%PDF-1.4 peca"


@pytest.mark.parametrize("status", [403, 503])
@responses.activate
def test_cposg_desafio_do_cloudflare_encerra_o_lote_como_bloqueio(status: int) -> None:
    """O desafio com ``cf-mitigated: challenge`` (403 ou 503) é bloqueio anti-bot: o lote para sem novos pedidos."""
    responses.add(
        responses.GET,
        busca_url(API_URL_2G),
        body=_DESAFIO_CLOUDFLARE,
        status=status,
        content_type="text/html",
        headers={"cf-mitigated": "challenge"},
    )
    cnjs = [CNJ_APELACAO, CNJ_AGRAVO]
    with pytest.warns(BloqueioAntiBotWarning):
        df = jus.scraper("trf1", sleep_time=0).cposg(cnjs)

    assert list(df["motivo_falha"]) == ["bloqueio_anti_bot", "bloqueio_anti_bot"]
    assert df["processo"].isna().all()
    assert len(responses.calls) == 1


@pytest.mark.parametrize(
    ("status", "ray_id", "sufixo"),
    [(403, "8f1e2d3c4b5a6978-GRU", " Ray ID: 8f1e2d3c4b5a6978-GRU."), (503, None, "")],
)
def test_desafio_do_cloudflare_diz_o_status_real_e_o_cloudflare(status: int, ray_id: str | None, sufixo: str) -> None:
    """A mensagem do desafio traz o HTTP que veio e o Cloudflare, não o 403 e o Akamai da mensagem padrão."""
    url = busca_url(API_URL_2G)
    cabecalhos = {"cf-mitigated": "challenge"} | ({"cf-ray": ray_id} if ray_id else {})
    with pytest.raises(BotChallengeBlockedError) as bloqueio:
        guarda_anti_bot(resposta_falsa(_DESAFIO_CLOUDFLARE, status, headers=cabecalhos, url=url), "TRF1")

    erro = bloqueio.value
    assert (erro.tribunal, erro.url, erro.bot_manager, erro.reference) == ("TRF1", url, "Cloudflare", ray_id)
    assert str(erro) == (
        f"O Cloudflare do TRF1 respondeu com um desafio (HTTP {status}) em "
        "https://pje2g-consultapublica.trf1.jus.br/consultapublica/api/v1/processos. "
        "O desafio só se resolve num navegador que executa JavaScript, o que o raspador não faz. "
        "Aguarde alguns minutos ou troque de IP antes de tentar de novo, o que pode não bastar "
        "enquanto o Cloudflare desafiar essa conexão." + sufixo
    )


@responses.activate
def test_cposg_403_sem_desafio_nao_e_bloqueio() -> None:
    """403 sem ``cf-mitigated`` nem marca do Akamai segue como erro HTTP do CNJ, e o lote continua."""
    responses.add(responses.GET, busca_url(API_URL_2G), body=b"Forbidden", status=403)
    with pytest.warns(UserWarning, match=f"processo {CNJ_APELACAO}") as avisos:
        df = jus.scraper("trf1", sleep_time=0).cposg([CNJ_APELACAO, CNJ_AGRAVO])

    assert not any(isinstance(a.message, BloqueioAntiBotWarning) for a in avisos)
    assert "bloqueio_anti_bot" not in set(df["motivo_falha"])
    assert df["motivo_falha"].notna().all()
    # As 3 tentativas do retry de status em cada CNJ: o 403 comum não encerra o lote.
    assert len(responses.calls) == 6


@pytest.mark.usefixtures("tls_real")
def test_tls_de_navegador_so_no_2o_grau() -> None:
    """O 2º grau sai pelo ``curl_cffi``; o 1º grau, que responde ao ``requests``, não."""
    session = jus.scraper("trf1").session
    assert isinstance(session.get_adapter(busca_url(API_URL_2G)), TLSNavegadorAdapter)
    assert not isinstance(session.get_adapter(busca_url(API_URL_1G)), TLSNavegadorAdapter)


@pytest.mark.usefixtures("tls_real")
def test_sem_o_extra_cposg_levanta_extra_ausente_com_o_trf1(extra_ausente) -> None:
    """Sem o ``curl_cffi``, o ``cposg`` levanta ``ExtraAusenteError`` aberto pela sigla do TRF1."""
    extra_ausente("curl_cffi.requests")

    with pytest.raises(ExtraAusenteError, match=r"^TRF1: .*`curl_cffi`.*juscraper\[tls\]"):
        jus.scraper("trf1", sleep_time=0).cposg(CNJ_APELACAO)


def test_cposg_parse_recusa_entrada_que_nao_e_dicionario() -> None:
    """Item de ``brutos`` que não é dicionário nem ``None`` levanta ``TypeError``."""
    with pytest.raises(TypeError, match="não o HTML"):
        jus.scraper("trf1").cposg_parse(["<html></html>"], [CNJ_APELACAO])  # type: ignore[list-item]  # HTML no lugar do dicionário, de propósito


def test_cposg_parse_none_vira_linha_so_com_id_cnj() -> None:
    """``None`` do download vira linha só com ``id_cnj``, sem ``motivo_falha``."""
    df = jus.scraper("trf1").cposg_parse([None], [CNJ_APELACAO])
    assert list(df.columns) == ["id_cnj", *COLUNAS_DETALHE]
    assert pd.isna(df.iloc[0]["processo"])
