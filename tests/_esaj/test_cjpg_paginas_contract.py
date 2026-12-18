"""Seleção de páginas e pasta do ``cjpg_download`` do eSAJ, com as linhas reais do portal falso.

Cada página do portal falso (``tests/_esaj/_portal_cjpg.py``) é a página real
com dez linhas reais, deslocadas de uma em uma entre as páginas: nenhuma repete
o conjunto de outra, e a conferência das páginas passa como no portal. Com
``paginas`` explícito não há novas passadas; elas têm contrato próprio em
``test_cjpg_passadas.py``.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from tests._esaj._portal_cjpg import PortalFalso, no_lugar_do_aviso
from tests._helpers import load_sample, relogio_do_intervalo

AVISO_VAZIO = "Não foi encontrado nenhum resultado correspondente à busca realizada."


def _baixar(tmp_path, n_pags: int, *, tribunal: str = "tjsp", sleep_time: float = 0, **kwargs):
    """Os arquivos gravados e o portal de uma busca de ``n_pags`` páginas cheias."""
    paginas = {pagina: [(pagina - 1 + i) % 22 for i in range(10)] for pagina in range(1, n_pags + 1)}
    portal = PortalFalso(tribunal, [paginas], total=10 * n_pags)
    scraper = jus.scraper(tribunal, download_path=str(tmp_path), sleep_time=sleep_time)
    pasta = scraper.cjpg_download("dano moral", **kwargs)
    return sorted(arquivo.name for arquivo in Path(pasta).iterdir()), portal


def _arquivos(*paginas: int) -> list[str]:
    return [f"cjpg_{pagina:05d}.html" for pagina in paginas]


def _trocas(portal: PortalFalso) -> list[int]:
    return [pagina for _busca, pagina in portal.paginas_pedidas]


@pytest.mark.parametrize(
    ("n_pags", "paginas", "esperadas"),
    [
        (3, range(1, 2), [1]),
        (5, range(1, 4), [1, 2, 3]),
        (20, range(6, 11), [6, 7, 8, 9, 10]),  # sem a página 1, que só abre a busca
        (3, range(1, 101), [1, 2, 3]),  # além do total
    ],
)
@responses.activate
def test_baixa_as_paginas_pedidas(tmp_path, mocker, n_pags, paginas, esperadas):
    relogio_do_intervalo(mocker)
    arquivos, portal = _baixar(tmp_path, n_pags, paginas=paginas)
    assert arquivos == _arquivos(*esperadas)
    assert _trocas(portal) == [pagina for pagina in esperadas if pagina > 1]


@pytest.mark.parametrize(
    ("paginas", "esperadas", "pausas_esperadas"),
    [([1, 3, 99], [1, 3], [0.25]), (range(1, 8, 2), [1, 3, 5], [0.25, 0.25])],
)
@responses.activate
def test_lista_esparsa_e_passo_mantem_a_ordem_e_a_pausa(tmp_path, mocker, paginas, esperadas, pausas_esperadas):
    pausas = relogio_do_intervalo(mocker)
    arquivos, portal = _baixar(tmp_path, 5 if isinstance(paginas, range) else 3, paginas=paginas, sleep_time=0.25)
    assert arquivos == _arquivos(*esperadas)
    assert _trocas(portal) == esperadas[1:]
    assert pausas == pausas_esperadas


@responses.activate
def test_pagina_repetida_e_alem_do_total(tmp_path, mocker, caplog):
    """A página além do total sai num aviso no logger do tribunal; a repetida baixa uma vez."""
    relogio_do_intervalo(mocker)
    with caplog.at_level(logging.WARNING, logger="juscraper.tjsp"):
        arquivos, portal = _baixar(tmp_path, 3, paginas=[2, 2, 99])

    assert arquivos == _arquivos(2)
    assert _trocas(portal) == [2]
    assert [(r.name, r.getMessage()) for r in caplog.records if r.name == "juscraper.tjsp"] == [
        ("juscraper.tjsp", "TJSP: página 99 fora do intervalo 1-3"),
    ]


@responses.activate
def test_aviso_sai_no_logger_do_tribunal(tmp_path, mocker, caplog):
    relogio_do_intervalo(mocker)
    with caplog.at_level(logging.WARNING, logger="juscraper.tjms"):
        arquivos, _ = _baixar(tmp_path, 2, tribunal="tjms", paginas=[1, 5])

    assert arquivos == _arquivos(1)
    assert [(r.name, r.getMessage()) for r in caplog.records if r.name.startswith("juscraper.tj")] == [
        ("juscraper.tjms", "TJMS: página 5 fora do intervalo 1-2"),
    ]


@responses.activate
def test_diretorio_vale_so_para_a_chamada(tmp_path, mocker):
    relogio_do_intervalo(mocker)
    PortalFalso("tjsp", [{1: list(range(10))}] * 2, total=10)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path / "padrao"))

    pasta = Path(scraper.cjpg_download("dano moral", paginas=1, diretorio=tmp_path / "alternativo"))

    assert pasta.is_relative_to(tmp_path / "alternativo")
    assert scraper.download_path == str(tmp_path / "padrao")
    assert Path(scraper.cjpg_download("dano moral", paginas=1)).is_relative_to(tmp_path / "padrao")


@responses.activate
def test_busca_vazia_grava_so_a_pagina_1(tmp_path, mocker):
    relogio_do_intervalo(mocker)
    PortalFalso("tjsp", [{1: "vazia"}])
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    pasta = Path(scraper.cjpg_download("dano moral", paginas=[3], tentativas_no_zero=1))

    assert sorted(arquivo.name for arquivo in pasta.iterdir()) == _arquivos(1)
    assert AVISO_VAZIO in (pasta / "cjpg_00001.html").read_text(encoding="utf-8")
    assert len(responses.calls) == 1


def _primeira_pagina(html: str) -> None:
    responses.add(
        responses.GET, "https://esaj.tjsp.jus.br/cjpg/pesquisar.do", body=html, content_type="text/html; charset=utf-8"
    )


@responses.activate
def test_contagem_que_falha_grava_a_pagina_1_e_mantem_a_causa(tmp_path, caplog):
    """A página de captcha no lugar da página 1: ``ValueError`` com o HTML salvo, criado com a pasta que não existia."""
    captcha = '<div class="mensagemErro">Falha na verificação do captcha. Nenhum resultado encontrado.</div>'
    html = no_lugar_do_aviso(captcha)
    _primeira_pagina(html)
    pasta = tmp_path / "ainda_nao_existe"

    with (
        caplog.at_level(logging.ERROR, logger="juscraper.cjpg_download"),
        pytest.raises(ValueError, match="Captcha não foi resolvido") as erro,
    ):
        jus.scraper("tjsp", download_path=str(pasta)).cjpg_download("dano moral")

    assert isinstance(erro.value.__cause__, ValueError)
    (salvo,) = (pasta / "cjpg_debug").glob("cjpg_primeira_pagina_*.html")
    assert salvo.read_text(encoding="utf-8") == html
    assert str(salvo) in str(erro.value)
    assert any(
        "Erro ao extrair número de páginas" in r.getMessage() and str(salvo) in r.getMessage()
        for r in caplog.records
        if r.levelno == logging.ERROR
    )


@responses.activate
def test_pagina_sem_contagem_mantem_o_tipo_do_erro(tmp_path):
    """O formulário sem o aviso no lugar da página 1 sobe como ``PaginaInesperadaError``, com o HTML salvo."""
    _primeira_pagina(load_sample("tjsp", "cjpg/no_results.html").replace(AVISO_VAZIO, ""))

    with pytest.raises(PaginaInesperadaError, match=r"não traz a contagem.*HTML salvo em") as erro:
        jus.scraper("tjsp", download_path=str(tmp_path)).cjpg_download("dano moral")

    assert erro.value.tribunal == "TJSP"
    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
