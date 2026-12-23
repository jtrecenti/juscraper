"""Gerador de tokens do hCaptcha do TSE (``courts/tse/navegador.py``), com um Playwright falso."""
import sys
import threading
import types
from contextlib import contextmanager
from typing import Any

import pytest

from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.courts.tse import navegador
from juscraper.courts.tse.navegador import PAGINA_DA_BUSCA, TokenDoCaptchaError, com_gerador_de_token


class _ErroDoPlaywright(Exception):
    pass


class _Page:
    def __init__(self, tokens, titulo="Jurisprudência da Justiça Eleitoral"):
        self.tokens = list(tokens)
        self.titulo = titulo
        self.urls = []
        self.threads = set()

    def goto(self, url, **_kwargs):
        self.urls.append(url)

    def title(self):
        return self.titulo

    def wait_for_function(self, *_args, **_kwargs):
        return True

    def evaluate(self, _js, _prazo):
        self.threads.add(threading.current_thread().name)
        token = self.tokens.pop(0)
        if isinstance(token, Exception):
            raise token
        return token


class _Processo:
    def __init__(self):
        self.encerrado = False

    def poll(self):
        return 0 if self.encerrado else None

    def terminate(self):
        self.encerrado = True


@pytest.fixture
def chrome(mocker, monkeypatch):
    """Troca o Chrome e o Playwright por falsos; devolve uma função que monta a página."""
    estado: dict[str, Any] = {}

    def montar(tokens, **kwargs):
        page = _Page(tokens, **kwargs)
        processo = _Processo()
        browser = types.SimpleNamespace(contexts=[types.SimpleNamespace(pages=[page])])

        @contextmanager
        def sync_playwright():
            yield types.SimpleNamespace(chromium=types.SimpleNamespace(connect_over_cdp=lambda _url: browser))

        sync_api = types.SimpleNamespace(sync_playwright=sync_playwright, Error=_ErroDoPlaywright)
        monkeypatch.setitem(sys.modules, "playwright", types.SimpleNamespace(sync_api=sync_api))
        monkeypatch.setitem(sys.modules, "playwright.sync_api", sync_api)
        localizar = mocker.patch.object(navegador, "localizar_navegador", return_value="/usr/bin/google-chrome")
        mocker.patch.object(navegador, "abrir_navegador", return_value=(processo, 9222))
        mocker.patch.object(navegador, "encerrar_navegador", side_effect=lambda p: p.terminate())
        estado.update(page=page, processo=processo, localizar=localizar)
        return estado

    return montar


def test_cada_chamada_gera_um_token_novo_e_o_navegador_fecha_no_fim(chrome):
    estado = chrome(["a", "b"])

    resultado = com_gerador_de_token(lambda gerar: [gerar(), gerar()])

    assert resultado == ["a", "b"]
    assert estado["page"].urls == [PAGINA_DA_BUSCA]
    assert estado["processo"].encerrado
    # O Playwright roda no worker, fora da thread de quem chama.
    assert estado["page"].threads == {"juscraper-tse-hcaptcha"}


def test_erro_do_trabalho_fecha_o_navegador(chrome):
    estado = chrome(["a"])

    def trabalho(_gerar):
        raise RuntimeError("falha na coleta")

    with pytest.raises(RuntimeError, match="falha na coleta"):
        com_gerador_de_token(trabalho)

    assert estado["processo"].encerrado


def test_portal_bloqueado_pelo_akamai_levanta_sem_esperar_o_widget(chrome):
    estado = chrome([], titulo="Access Denied")

    with pytest.raises(BotChallengeBlockedError):
        com_gerador_de_token(lambda gerar: gerar())

    assert estado["processo"].encerrado


def test_desafio_do_hcaptcha_vira_token_do_captcha_error(chrome):
    chrome([_ErroDoPlaywright("prazo esgotado")])

    with pytest.raises(TokenDoCaptchaError, match="desafio"):
        com_gerador_de_token(lambda gerar: gerar())


@pytest.mark.parametrize("token", ["", None])
def test_token_vazio_e_recusado(chrome, token):
    chrome([token])

    with pytest.raises(TokenDoCaptchaError, match="vazio"):
        com_gerador_de_token(lambda gerar: gerar())


def test_navegador_informado_e_procurado_com_a_dica_do_tse(chrome):
    estado = chrome(["a"])

    com_gerador_de_token(lambda gerar: gerar(), navegador="/opt/chrome")

    estado["localizar"].assert_called_once_with(
        "/opt/chrome", uso=navegador.USO, parametro='jus.scraper("tse", navegador=...)'
    )
