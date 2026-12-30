"""O hCaptcha do TSE (``HCAPTCHA_DO_TSE``, em ``courts/tse/client.py``), com um Chrome falso.

O que vale para toda fonte fica em ``tests/core/test_token_no_navegador.py``;
aqui ficam a página do TSE, o bloqueio do Akamai e a coleta do ``cjsg``.
"""
import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.token_no_navegador import ChromeDoCaptcha
from juscraper.courts.tse.client import HCAPTCHA_DO_TSE
from tests._chrome_falso import montar_chrome
from tests._helpers import corpo_json_enviado, load_sample

URL_TSE = "https://sjur-pesquisa-api.tse.jus.br/tse/sjur-pesquisa-backend/rest/public/pesquisa"


@pytest.fixture
def chrome(request, mocker):
    """Troca o Chrome por um falso; devolve uma função que monta a página."""

    def montar(tokens, titulo="Jurisprudência da Justiça Eleitoral"):
        return montar_chrome(request, mocker, tokens, titulo=titulo)

    return montar


def test_a_pagina_e_a_da_busca_do_tse(chrome):
    estado = chrome(["a"])
    gerador = ChromeDoCaptcha(HCAPTCHA_DO_TSE)

    assert gerador.token() == "a"
    gerador.fechar()

    assert estado["page"].urls == [HCAPTCHA_DO_TSE.url]
    assert estado["page"].threads == {"juscraper-tse-hcaptcha"}


def test_portal_bloqueado_pelo_akamai_levanta_sem_esperar_o_widget(chrome):
    estado = chrome([], titulo="Access Denied")

    with pytest.raises(BotChallengeBlockedError) as erro:
        ChromeDoCaptcha(HCAPTCHA_DO_TSE).token()

    # O "Access Denied" é o bloqueio do IP: a mensagem é a padrão, testada no core.
    assert erro.value.args == BotChallengeBlockedError("TSE", HCAPTCHA_DO_TSE.url, bot_manager="Akamai").args
    assert estado["fechado"].wait(5)


def test_navegador_informado_e_procurado_com_a_dica_do_tse(chrome):
    estado = chrome(["a"])

    with jus.scraper("tse", navegador="/opt/chrome") as tse:
        tse._gerador_de_token(HCAPTCHA_DO_TSE)()  # noqa: SLF001 - o gerador que o cjsg usa

    estado["localizar"].assert_called_once_with(
        "/opt/chrome", uso=HCAPTCHA_DO_TSE.uso, parametro='jus.scraper("tse", navegador=...)', tribunal="TSE"
    )


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_retomada_grava_a_pasta_na_thread_de_quem_chama(chrome, tmp_path):
    """A pasta de retomada (SQLite) só aceita a thread que a abriu: a coleta fica fora da thread do Chrome."""
    estado = chrome(["a", "b"])
    # A porta de depuração do Chrome falso é um servidor local de verdade.
    responses.add_passthru("http://127.0.0.1")
    for pagina in ("results_normal_page_01.json", "results_normal_page_02.json"):
        responses.add(
            responses.POST, URL_TSE, body=load_sample("tse", f"cjsg/{pagina}"), content_type="application/json"
        )
    tse = jus.scraper("tse")

    primeira = tse.cjsg("propaganda antecipada", paginas=[1, 2], tamanho_pagina=3, retomada=tmp_path / "coleta")
    # Completa, a coleta é relida da pasta, sem token nem Chrome.
    de_novo = tse.cjsg("propaganda antecipada", paginas=[1, 2], tamanho_pagina=3, retomada=tmp_path / "coleta")

    assert len(responses.calls) == 2
    assert [corpo_json_enviado(c.request)["captchaToken"] for c in responses.calls] == ["a", "b"]
    assert estado["abrir"].call_count == 1
    # O Chrome fica aberto para a chamada seguinte, até ``close()``.
    assert not estado["processo"].encerrado
    tse.close()
    assert estado["processo"].encerrado
    pd.testing.assert_frame_equal(primeira, de_novo)
