"""Testes granulares do download de cjsg da família eSAJ (``_esaj/download.py``).

Cobrem o que os contratos por tribunal não alcançam: os GETs das páginas
seguintes na aba de decisões monocráticas, cujos samples reais cabem todos em
uma página, a primeira página gravada em busca sem resultado, a conferência de
cada página baixada (``CONTRIBUTING.md`` > **Conferência de cada resposta**) e
o tamanho de página de cada tribunal.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import responses
from bs4 import BeautifulSoup
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._esaj.download import download_cjsg_pages
from tests._helpers import load_sample_bytes, params_enviados

BASE = "https://esaj.tjac.jus.br/"


def _baixar(tmp_path: Path, *, tipo_decisao: str, n_pags: int) -> Path:
    return Path(
        download_cjsg_pages(
            scraper=jus.scraper("tjac"),
            base_url=BASE,
            download_path=str(tmp_path),
            body={},
            tipo_decisao=tipo_decisao,
            paginas=None,
            get_n_pags_callback=lambda _html: n_pags,
            sleep_time=0,
        )
    )


def _add(metodo: str, caminho: str, body: bytes = b"<html></html>", **kwargs) -> None:
    responses.add(metodo, f"{BASE}cjsg/{caminho}", body=body, status=200, **kwargs)


def _paginas_reais(sigla: str = "tjac") -> dict[str, bytes]:
    return {
        pagina: load_sample_bytes(sigla, f"cjsg/results_normal_page_0{pagina}.html") for pagina in ("1", "2")
    }


@responses.activate
@pytest.mark.parametrize(("tipo_decisao", "aba"), [("acordao", "A"), ("monocratica", "D")])
def test_paginas_seguintes_pedem_a_aba_do_tipo_de_decisao(tmp_path, tipo_decisao, aba):
    _add(responses.POST, "resultadoCompleta.do")
    for pagina, corpo in _paginas_reais().items():
        _add(
            responses.GET,
            "trocaDePagina.do",
            corpo,
            match=[query_param_matcher({"tipoDeDecisao": aba, "pagina": pagina})],
        )

    pasta = _baixar(tmp_path, tipo_decisao=tipo_decisao, n_pags=2)

    gets = [params_enviados(chamada.request) for chamada in responses.calls if chamada.request.method == "GET"]
    assert [(params["tipoDeDecisao"], params["pagina"]) for params in gets] == [(aba, "1"), (aba, "2")]
    assert len(list(pasta.iterdir())) == 2


@responses.activate
def test_busca_sem_resultado_guarda_a_primeira_pagina(tmp_path):
    _add(responses.POST, "resultadoCompleta.do")
    _add(responses.GET, "trocaDePagina.do")

    pasta = _baixar(tmp_path, tipo_decisao="acordao", n_pags=0)

    assert [arquivo.read_bytes() for arquivo in pasta.iterdir()] == [b"<html></html>"]


def _baixar_duas_paginas(tmp_path: Path, sigla: str, segunda: bytes) -> Path:
    scraper = jus.scraper(sigla, download_path=str(tmp_path))
    base = scraper.BASE_URL
    responses.add(responses.POST, f"{base}cjsg/resultadoCompleta.do", body=b"<html></html>")
    primeira = load_sample_bytes(sigla, "cjsg/results_normal_page_01.html")
    for pagina, corpo in (("1", primeira), ("2", segunda)):
        responses.add(
            responses.GET,
            f"{base}cjsg/trocaDePagina.do",
            body=corpo,
            match=[query_param_matcher({"tipoDeDecisao": "A", "pagina": pagina})],
        )
    return Path(scraper.cjsg_download("dano moral", paginas=[1, 2]))


_ESAJ_CJSG = ("tjac", "tjal", "tjam", "tjce", "tjms", "tjsp")


@responses.activate
@pytest.mark.parametrize("sigla", _ESAJ_CJSG)
def test_pagina_seguinte_que_repete_a_primeira_levanta(tmp_path, sigla, mocker):
    """O portal que ignora o pedido de página devolve a 1 de novo: a coleta não fica com ela duplicada."""
    mocker.patch("juscraper.courts._esaj.download.time.sleep")
    with pytest.raises(PaginaInesperadaError, match="repete os itens da página 1"):
        _baixar_duas_paginas(tmp_path, sigla, load_sample_bytes(sigla, "cjsg/results_normal_page_01.html"))


@responses.activate
@pytest.mark.parametrize("sigla", _ESAJ_CJSG)
def test_pagina_seguinte_que_nao_e_de_resultados_levanta(tmp_path, sigla, mocker):
    """A resposta do formulário (sem o input de total) no lugar da página 2 não vira página vazia."""
    mocker.patch("juscraper.courts._esaj.download.time.sleep")
    with pytest.raises(PaginaInesperadaError, match="não é uma página de resultados"):
        _baixar_duas_paginas(tmp_path, sigla, load_sample_bytes(sigla, "cjsg/post_initial.html"))


@responses.activate
@pytest.mark.parametrize("sigla", _ESAJ_CJSG)
def test_paginas_1_e_2_reais_passam_na_conferencia(tmp_path, sigla, mocker):
    mocker.patch("juscraper.courts._esaj.download.time.sleep")
    pasta = _baixar_duas_paginas(tmp_path, sigla, load_sample_bytes(sigla, "cjsg/results_normal_page_02.html"))
    assert sorted(arquivo.name for arquivo in pasta.iterdir()) == ["cjsg_00001.html", "cjsg_00002.html"]


@responses.activate
@pytest.mark.parametrize(("sigla", "paginas_esperadas"), [("tjac", 2), ("tjam", 3), ("tjms", 1)])
def test_total_de_paginas_usa_o_tamanho_de_pagina_do_tribunal(tmp_path, sigla, paginas_esperadas, mocker):
    """25 resultados: 2 páginas de 20 no TJAC, 3 de 10 no TJAM e 1 de 100 no TJMS.

    Com 20 fixo, o TJAM baixava só metade das páginas, e o TJMS pedia páginas
    além do fim, que o portal devolve vazias.
    """
    mocker.patch("juscraper.courts._esaj.download.time.sleep")
    scraper = jus.scraper(sigla, download_path=str(tmp_path))
    base = scraper.BASE_URL
    primeira = load_sample_bytes(sigla, "cjsg/results_normal_page_01.html")
    primeira = re.sub(rb'(id="totalResultadoAbaRetornoFiltro-A" type="hidden" value=")\d+', rb"\g<1>25", primeira)
    if sigla == "tjms":  # 100 linhas na página de 100: a busca de 25 traz 25 linhas
        primeira = _so_as_primeiras_linhas(primeira, 25)
    responses.add(responses.POST, f"{base}cjsg/resultadoCompleta.do", body=b"<html></html>")
    responses.add(
        responses.GET, f"{base}cjsg/trocaDePagina.do", body=primeira,
        match=[query_param_matcher({"tipoDeDecisao": "A", "pagina": "1"})],
    )
    segunda = load_sample_bytes(sigla, "cjsg/results_normal_page_02.html")
    for pagina in range(2, 6):
        responses.add(
            responses.GET, f"{base}cjsg/trocaDePagina.do",
            body=re.sub(rb'(?i)(cdacordao=")', rb"\g<1>" + str(pagina).encode(), segunda),  # acórdãos distintos
            match=[query_param_matcher({"tipoDeDecisao": "A", "pagina": str(pagina)})],
        )

    pasta = Path(scraper.cjsg_download("dano moral"))

    pedidas = [params_enviados(c.request)["pagina"] for c in responses.calls if c.request.method == "GET"]
    assert pedidas == [str(pagina) for pagina in range(1, paginas_esperadas + 1)]
    assert len(list(pasta.iterdir())) == paginas_esperadas


def _so_as_primeiras_linhas(html: bytes, quantas: int) -> bytes:
    """A página real com só as ``quantas`` primeiras linhas ``tr.fundocinza1``."""
    soup = BeautifulSoup(html, "html.parser")
    for linha in soup.select("tr.fundocinza1")[quantas:]:
        linha.decompose()
    return str(soup).encode("latin1", "replace")
