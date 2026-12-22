"""Fábrica de tokens do reCAPTCHA do TJMS com um Playwright falso (sem navegador nem rede)."""
from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

import pytest

from juscraper.courts.tjms import recaptcha
from juscraper.courts.tjms.recaptcha import ACAO, CHAVE_DO_SITE, FabricaDeTokens

PAGINA = "https://esaj.tjms.jus.br/cpopg5/open.do"


class _ErroFalso(Exception):
    """O ``playwright.sync_api.Error``."""


class _Pagina:
    def __init__(self, url: str = "about:blank", erro: Exception | None = None) -> None:
        self.url = url
        self.erro = erro
        self.gotos: list[str] = []
        self.avaliacoes: list[Any] = []

    def goto(self, url: str, **_kwargs: object) -> None:
        self.gotos.append(url)
        self.url = url

    def wait_for_function(self, _js: str, **_kwargs: object) -> None:
        if self.erro is not None:
            raise self.erro

    def evaluate(self, _js: str, argumentos: Any) -> str:
        self.avaliacoes.append(argumentos)
        return f"token-{len(self.avaliacoes)}"


class _Contexto:
    def __init__(self, pagina: _Pagina) -> None:
        self.pages = [pagina]


class _Playwright:
    """``sync_playwright()``: conta as conexões e devolve sempre o mesmo navegador."""

    def __init__(self, pagina: _Pagina) -> None:
        self.contexto = _Contexto(pagina)
        self.conexoes: list[str] = []
        self.chromium = self

    def connect_over_cdp(self, endereco: str) -> types.SimpleNamespace:
        self.conexoes.append(endereco)
        return types.SimpleNamespace(contexts=[self.contexto])

    def __enter__(self) -> _Playwright:
        return self

    def __exit__(self, *_erro: object) -> None:
        return None


@pytest.fixture
def navegador(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """O Chrome falso: o que ``abrir_navegador`` recebeu e quantas vezes ``encerrar_navegador`` rodou."""
    estado: dict[str, Any] = {"abertos": [], "encerrados": 0, "pagina": _Pagina()}
    processo = object()

    def abrir(executavel: str, perfil: Path, *, sem_janela: bool = False) -> tuple[object, int]:
        estado["abertos"].append((executavel, perfil, sem_janela))
        return processo, 9222

    def encerrar(aberto: object) -> None:
        assert aberto is processo
        estado["encerrados"] += 1

    playwright = _Playwright(estado["pagina"])
    estado["playwright"] = playwright
    sync_api = types.SimpleNamespace(sync_playwright=lambda: playwright, Error=_ErroFalso)
    monkeypatch.setitem(sys.modules, "playwright", types.SimpleNamespace(sync_api=sync_api))
    monkeypatch.setattr(recaptcha, "localizar_navegador", lambda **_kwargs: "/usr/bin/chromium")
    monkeypatch.setattr(recaptcha, "abrir_navegador", abrir)
    monkeypatch.setattr(recaptcha, "encerrar_navegador", encerrar)
    return estado


def test_abre_sem_janela_no_primeiro_token_e_da_um_token_por_chamada(navegador):
    with FabricaDeTokens(PAGINA, tribunal="TJMS", uso="o cpopg") as fabrica:
        assert not navegador["abertos"]
        assert fabrica.token() == "token-1"
        perfil = Path(navegador["abertos"][0][1])
        assert perfil.is_dir()
        assert fabrica.token() == "token-2"

    assert navegador["abertos"][0][::2] == ("/usr/bin/chromium", True)
    assert navegador["encerrados"] == 1
    assert not perfil.exists()
    pagina = navegador["pagina"]
    # A aba navega até a consulta só na primeira vez; o token seguinte reaproveita a página.
    assert pagina.gotos == [PAGINA]
    assert pagina.avaliacoes == [[CHAVE_DO_SITE, ACAO]] * 2
    # O Playwright se liga a cada token e se desliga no fim dele.
    assert navegador["playwright"].conexoes == ["http://127.0.0.1:9222"] * 2


def test_falha_do_navegador_vira_runtime_error_sem_detalhes(navegador):
    navegador["pagina"].erro = _ErroFalso("Timeout 60000ms exceeded em https://esaj.tjms.jus.br/segredo")

    with (
        FabricaDeTokens(PAGINA, tribunal="TJMS", uso="o cpopg") as fabrica,
        pytest.raises(RuntimeError, match=r"^TJMS: o navegador não deu o token do reCAPTCHA \(_ErroFalso\)\.$"),
    ):
        fabrica.token()

    assert navegador["encerrados"] == 1


def test_lote_sem_token_nao_abre_o_navegador(navegador):
    fabrica = FabricaDeTokens(PAGINA, tribunal="TJMS", uso="o cpopg")
    with pytest.raises(RuntimeError, match="fora do contexto"):
        fabrica.token()
    with fabrica:
        pass
    fabrica.fechar()
    assert not navegador["abertos"]
    assert navegador["encerrados"] == 0


def test_sem_chrome_levanta_com_o_uso_na_mensagem(monkeypatch, navegador):
    def sem_navegador(**kwargs: object) -> str:
        raise RuntimeError(f"{kwargs['uso']} precisa do Google Chrome")

    monkeypatch.setattr(recaptcha, "localizar_navegador", sem_navegador)

    with pytest.raises(RuntimeError, match=r"^TJMS: o cpopg precisa do Google Chrome"):
        FabricaDeTokens(PAGINA, tribunal="TJMS", uso="o cpopg").__enter__()

    assert not navegador["abertos"]
