"""Gerador de tokens do hCaptcha do TSE (``courts/tse/navegador.py``), com um Playwright e um Chrome falsos."""
import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.courts.tse import navegador
from juscraper.courts.tse.navegador import PAGINA_DA_BUSCA, TokenDoCaptchaError, gerador_de_token
from tests._chrome_falso import ErroDoPlaywrightFalso, montar_chrome
from tests._helpers import corpo_json_enviado, load_sample

URL_TSE = "https://sjur-pesquisa-api.tse.jus.br/tse/sjur-pesquisa-backend/rest/public/pesquisa"


@pytest.fixture
def chrome(mocker, monkeypatch):
    """Troca o Chrome e o Playwright por falsos; devolve uma função que monta a página."""

    def montar(tokens, titulo="Jurisprudência da Justiça Eleitoral"):
        return montar_chrome(mocker, monkeypatch, tokens, titulo=titulo)

    return montar


def test_cada_chamada_gera_um_token_novo_e_o_navegador_fecha_no_fim(chrome):
    estado = chrome(["a", "b"])

    with gerador_de_token() as gerar:
        resultado = [gerar(), gerar()]

    assert resultado == ["a", "b"]
    assert estado["page"].urls == [PAGINA_DA_BUSCA]
    assert estado["processo"].encerrado
    # O Playwright roda todo numa thread só, fora da de quem chama.
    assert estado["page"].threads == {"juscraper-tse-hcaptcha"}


def test_sem_pedido_de_token_o_navegador_nem_abre(chrome):
    estado = chrome(["a"])

    with gerador_de_token():
        pass

    assert estado["page"].urls == []
    estado["abrir"].assert_not_called()


def test_erro_de_quem_chama_fecha_o_navegador(chrome):
    estado = chrome(["a"])

    def coletar():
        with gerador_de_token() as gerar:
            gerar()
            raise RuntimeError("falha na coleta")

    with pytest.raises(RuntimeError, match="falha na coleta"):
        coletar()

    # Na saída por exceção, o fechamento fica na fila da thread, sem espera.
    assert estado["fechado"].wait(5)


def test_portal_bloqueado_pelo_akamai_levanta_sem_esperar_o_widget(chrome):
    estado = chrome([], titulo="Access Denied")

    with pytest.raises(BotChallengeBlockedError) as erro, gerador_de_token() as gerar:
        gerar()

    # O "Access Denied" é o bloqueio do IP: a mensagem é a padrão, testada no core.
    assert erro.value.args == BotChallengeBlockedError("TSE", PAGINA_DA_BUSCA, bot_manager="Akamai").args

    assert estado["fechado"].wait(5)


def test_chrome_que_nao_abre_a_pagina_fecha_antes_do_proximo_token(chrome):
    """A abertura que falha não deixa a janela aberta ao lado da que o próximo token abre."""
    estado = chrome([], titulo="Access Denied")

    with gerador_de_token() as gerar:
        with pytest.raises(BotChallengeBlockedError):
            gerar()
        assert estado["fechado"].wait(5)


def test_desafio_do_hcaptcha_vira_token_do_captcha_error(chrome):
    chrome([ErroDoPlaywrightFalso("prazo esgotado")])

    with pytest.raises(TokenDoCaptchaError, match="desafio"), gerador_de_token() as gerar:
        gerar()


@pytest.mark.parametrize("token", ["", None])
def test_token_vazio_e_recusado(chrome, token):
    chrome([token])

    with pytest.raises(TokenDoCaptchaError, match="vazio"), gerador_de_token() as gerar:
        gerar()


def test_navegador_informado_e_procurado_com_a_dica_do_tse(chrome):
    estado = chrome(["a"])

    with gerador_de_token(navegador="/opt/chrome") as gerar:
        gerar()

    estado["localizar"].assert_called_once_with(
        "/opt/chrome", uso=navegador.USO, parametro='jus.scraper("tse", navegador=...)'
    )


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_retomada_grava_a_pasta_na_thread_de_quem_chama(chrome, tmp_path):
    """A pasta de retomada (SQLite) só aceita a thread que a abriu: a coleta fica fora da thread do Chrome."""
    estado = chrome(["a", "b"])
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
    assert estado["processo"].encerrado
    pd.testing.assert_frame_equal(primeira, de_novo)
