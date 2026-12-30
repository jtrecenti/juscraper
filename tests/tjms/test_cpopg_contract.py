"""Contratos offline do reCAPTCHA no ``cpopg`` do TJMS.

Os contratos comuns aos tribunais eSAJ (o processo lido, os documentos
públicos, o número sem processo) estão em
``tests/_esaj/test_cpopg_familia_contract.py``, que também roda o TJMS. Aqui
ficam os casos que só o reCAPTCHA tem: a busca recusada (``search_recusada.html``,
o formulário que o eSAJ devolve sem o token), as novas tentativas com outro
token, o lote encerrado, a falha do Chrome e o intervalo entre os tokens. O
Chrome sai trocado por um gerador falso (``trocar_o_recaptcha``).
"""
from __future__ import annotations

import itertools

import pytest
import responses

import juscraper as jus
from juscraper.core.token_no_navegador import TOKENS_POR_RECUSA, TokenDoCaptchaError
from juscraper.courts._esaj.recaptcha import INTERVALO_ENTRE_TOKENS, recaptcha_do_cpopg
from tests._esaj._cpopg_familia_contract import (
    _HTML,
    registrar_busca,
    registrar_uuid,
    trocar_o_recaptcha,
    url_cpopg,
)
from tests._helpers import chamadas_para, load_sample_bytes, params_enviados
from tests.fixtures.capture._esaj_cpopg import UUID_FICTICIO, cnj_ficticio
from tests.fixtures.capture.tjms import CPOPG_CNJ

CNJS = [cnj_ficticio(sequencial, 2024, "12", "0001") for sequencial in (1, 2, 3)]


def tokens_numerados():
    """``token-1``, ``token-2``... um a cada chamada."""
    contador = itertools.count(1)
    return lambda: f"token-{next(contador)}"


def registrar_recusa() -> None:
    """``search.do`` recusando qualquer token, com o formulário de ``search_recusada.html``."""
    registrar_uuid("tjms")
    responses.add(
        responses.GET,
        f"{url_cpopg('tjms')}search.do",
        body=load_sample_bytes("tjms", "cpopg/search_recusada.html"),
        content_type=_HTML,
    )


def tokens_enviados() -> list[str]:
    return [str(params_enviados(chamada)["recaptcha_response_token"]) for chamada in chamadas_para("search.do")]


@responses.activate
def test_recusa_do_token_tenta_outro_com_novo_uuid(tmp_path, mocker, pausas):
    """O formulário de volta é a recusa: a busca é refeita com outro token, a ``INTERVALO_ENTRE_TOKENS`` do anterior."""
    trocar_o_recaptcha(mocker, tokens_numerados())
    responses.add(
        responses.GET,
        f"{url_cpopg('tjms')}search.do",
        body=load_sample_bytes("tjms", "cpopg/search_recusada.html"),
        content_type=_HTML,
        match=[responses.matchers.query_param_matcher({"recaptcha_response_token": "token-1"}, strict_match=False)],
    )
    registrar_busca("tjms", CPOPG_CNJ, token="token-2")

    tabelas = jus.scraper("tjms", sleep_time=0, download_path=str(tmp_path)).cpopg(CPOPG_CNJ)

    assert tabelas["basicos"][["processo", "motivo_falha"]].values.tolist() == [[CPOPG_CNJ, None]]
    assert tokens_enviados() == ["token-1", "token-2"]
    # A recusa pede também outro uuidCaptcha à sessão.
    assert len(chamadas_para("captchaControleAcesso.do")) == 2
    assert {params_enviados(chamada)["uuidCaptcha"] for chamada in chamadas_para("search.do")} == {UUID_FICTICIO}
    assert pausas == [INTERVALO_ENTRE_TOKENS]


@responses.activate
def test_a_pausa_vem_antes_do_token(tmp_path, mocker, pausas):
    """O token vale poucos minutos: a busca refeita espera o ``sleep_time`` antes de gerá-lo, e não com ele na mão."""
    proximo = tokens_numerados()
    esperas_no_token = []

    def token() -> str:
        esperas_no_token.append(sum(pausas))
        return str(proximo())

    trocar_o_recaptcha(mocker, token)
    registrar_recusa()

    with pytest.warns(UserWarning, match="captcha_esgotado"):
        jus.scraper("tjms", sleep_time=180, download_path=str(tmp_path)).cpopg_download(CPOPG_CNJ)

    assert esperas_no_token == [180 * n for n in range(TOKENS_POR_RECUSA)]
    assert sum(pausas) == esperas_no_token[-1]


@pytest.mark.usefixtures("pausas")
@responses.activate
def test_recusas_seguidas_saem_captcha_esgotado_e_encerram_o_lote(tmp_path, mocker):
    """Cada busca tenta ``TOKENS_POR_RECUSA`` tokens; dois processos seguidos sem token aceito encerram o lote."""
    trocar_o_recaptcha(mocker, tokens_numerados())
    registrar_recusa()

    with pytest.warns(UserWarning, match=r"TJMSScraper\.cpopg: .*captcha_esgotado"):
        tabelas = jus.scraper("tjms", sleep_time=0, download_path=str(tmp_path)).cpopg(CNJS)

    basicos = tabelas["basicos"].set_index("processo")
    assert basicos.loc[CNJS, "motivo_falha"].tolist() == ["captcha_esgotado"] * 3
    # O terceiro CNJ sai sem busca.
    assert len(chamadas_para("search.do")) == 2 * TOKENS_POR_RECUSA
    assert len(set(tokens_enviados())) == 2 * TOKENS_POR_RECUSA


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_falha_do_chrome_encerra_o_lote_sem_busca(tmp_path, mocker):
    """O desafio ou a janela fechada valem para o lote inteiro (``bloqueio_anti_bot``)."""

    def sem_token() -> str:
        raise TokenDoCaptchaError(recaptcha_do_cpopg("https://esaj.tjms.jus.br/cpopg5/", "TJMS"), "prazo esgotado")

    trocar_o_recaptcha(mocker, sem_token)
    registrar_recusa()

    with pytest.warns(UserWarning, match=r"TJMSScraper\.cpopg: .*bloqueio_anti_bot"):
        tabelas = jus.scraper("tjms", sleep_time=0, download_path=str(tmp_path)).cpopg(CNJS)

    assert tabelas["basicos"]["motivo_falha"].tolist() == ["bloqueio_anti_bot"] * 3
    assert chamadas_para("search.do") == []


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_retomada_completa_nao_abre_o_chrome(tmp_path, mocker):
    """Relida da pasta, a coleta não pede token: o Chrome só abriria no primeiro."""
    tokens = mocker.Mock(side_effect=tokens_numerados())
    trocar_o_recaptcha(mocker, tokens)
    registrar_busca("tjms", CPOPG_CNJ, token="token-1")
    tjms = jus.scraper("tjms", sleep_time=0, download_path=str(tmp_path / "download"))

    primeira = tjms.cpopg(CPOPG_CNJ, retomada=tmp_path / "coleta")
    de_novo = tjms.cpopg(CPOPG_CNJ, retomada=tmp_path / "coleta")

    assert tokens.call_count == 1
    assert len(chamadas_para("search.do")) == 1
    assert primeira["basicos"]["processo"].tolist() == de_novo["basicos"]["processo"].tolist() == [CPOPG_CNJ]


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_navegador_informado_vai_para_o_gerador(tmp_path, mocker):
    """``jus.scraper("tjms", navegador=...)`` chega ao Chrome do reCAPTCHA."""
    chromes = trocar_o_recaptcha(mocker)
    registrar_busca("tjms", CPOPG_CNJ)

    jus.scraper("tjms", navegador="/opt/chrome", sleep_time=0, download_path=str(tmp_path)).cpopg(CPOPG_CNJ)

    assert chromes == ["/opt/chrome"]
    [(captcha, _navegador)] = chromes.criados
    assert captcha.url == "https://esaj.tjms.jus.br/cpopg5/open.do"
