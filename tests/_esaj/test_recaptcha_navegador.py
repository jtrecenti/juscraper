"""O reCAPTCHA do ``cpopg`` do eSAJ (``_esaj/recaptcha.py``) no gerador comum, com um Playwright e um Chrome falsos.

O gerador é o de :mod:`juscraper.core.token_no_navegador`, o mesmo do TSE
(``tests/tse/test_navegador.py``); aqui ficam a página do TJMS e o que só o
reCAPTCHA pede: esperar o token que a própria página gera e desligar a
renovação dela antes do primeiro token.
"""
import pytest
import requests
import responses

from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.core.html import parse_html
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.token_no_navegador import TokenDoCaptchaError, gerador_de_token
from juscraper.courts._esaj.recaptcha import (
    RecaptchaDoCpopg,
    RecaptchaSemTokenError,
    recaptcha_da_busca,
    recaptcha_do_cpopg,
)
from tests._chrome_falso import ErroDoPlaywrightFalso, montar_chrome

URL_CPOPG = "https://esaj.tjms.jus.br/cpopg5/"


@pytest.fixture(autouse=True)
def _intervalo_novo(monkeypatch):
    """O intervalo entre os tokens é da classe: sem isto, um teste esperaria pelo token do anterior."""
    monkeypatch.setattr(RecaptchaDoCpopg, "_intervalo_entre_tokens", IntervaloEntrePedidos())


@pytest.fixture
def chrome(mocker, monkeypatch):
    def montar(tokens):
        return montar_chrome(mocker, monkeypatch, tokens)

    return montar


def test_a_pagina_do_formulario_e_preparada_uma_vez_antes_dos_tokens(chrome):
    estado = chrome(["a", "b"])
    captcha = recaptcha_do_cpopg(URL_CPOPG, "TJMS")

    with gerador_de_token(captcha) as gerar:
        assert [gerar(), gerar()] == ["a", "b"]

    page = estado["page"]
    assert page.urls == [f"{URL_CPOPG}open.do"]
    # Espera o token que a própria página pede ao abrir, e só depois troca o ``loadCaptcha`` dela.
    assert page.esperas == [captcha.pronto]
    assert "id_recaptcha_response_token" in captcha.pronto
    assert page.scripts == [captcha.preparar]
    assert page.threads == {"juscraper-tjms-recaptcha"}
    assert estado["processo"].encerrado


def test_a_chave_do_site_sai_da_pagina_e_a_acao_e_a_do_formulario():
    """A chave muda com o tribunal e com o tempo: o script a lê do ``api.js?render=`` da página."""
    executar = recaptcha_do_cpopg(URL_CPOPG, "TJMS").executar

    assert "recaptcha/api.js" in executar
    assert "searchParams.get('render')" in executar
    assert "action: 'consulta'" in executar


def test_desafio_ou_prazo_esgotado_vira_recaptcha_sem_token(chrome, mocker):
    """No lote, a falha do Chrome é :class:`RecaptchaSemTokenError`, um bloqueio que encerra o lote."""
    chrome([ErroDoPlaywrightFalso("prazo esgotado")])

    with pytest.raises(RecaptchaSemTokenError, match="reCAPTCHA do TJMS") as erro, recaptcha_da_busca(
        URL_CPOPG, "TJMS", None
    ) as captcha:
        captcha.campos(mocker.Mock())

    assert isinstance(erro.value, BotChallengeBlockedError)
    assert isinstance(erro.value.__cause__, TokenDoCaptchaError)


def test_navegador_ausente_tambem_encerra_o_lote(chrome, mocker):
    estado = chrome(["a"])
    estado["localizar"].side_effect = RuntimeError("A consulta precisa do Google Chrome")

    with pytest.raises(RecaptchaSemTokenError, match="Google Chrome"), recaptcha_da_busca(
        URL_CPOPG, "TJMS", None
    ) as captcha:
        captcha.campos(mocker.Mock())

    estado["localizar"].assert_called_once_with(
        None, uso="a consulta de processos de 1º grau (cpopg) do TJMS", parametro='jus.scraper("tjms", navegador=...)'
    )


@pytest.mark.parametrize(
    "mensagem",
    ['<td id="mensagemRetorno"></td>', "", '<td id="mensagemRetorno">Esta página é protegida por reCAPTCHA</td>'],
    ids=["aviso_vazio", "sem_aviso", "aviso_do_recaptcha"],
)
def test_o_formulario_sem_outro_aviso_e_a_recusa_do_token(mensagem):
    assert RecaptchaDoCpopg.recusou(parse_html(f'<form id="formConsulta"></form><table>{mensagem}</table>'))


def test_o_formulario_com_o_aviso_de_erro_do_esaj_nao_e_recusa():
    pagina = '<form id="formConsulta"></form><table><td id="mensagemRetorno">Erro ao processar</td></table>'
    assert not RecaptchaDoCpopg.recusou(parse_html(pagina))


@responses.activate
def test_a_pagina_de_erro_no_lugar_do_uuid_e_inesperada():
    """O ``PaginaInesperadaError`` tem nova tentativa no download; o ``InvalidJSONResponseError``, não."""
    responses.post(f"{URL_CPOPG}captchaControleAcesso.do", body="<html>erro</html>", content_type="text/html")

    with pytest.raises(PaginaInesperadaError, match="uuidCaptcha"):
        RecaptchaDoCpopg(lambda: "token", URL_CPOPG, "TJMS").campos(requests.Session())
