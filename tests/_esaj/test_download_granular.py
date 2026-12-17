"""Testes granulares do download de cjsg da família eSAJ (``_esaj/download.py``).

Cobrem o que os contratos por tribunal não alcançam: os GETs das páginas
seguintes na aba de decisões monocráticas, cujos samples reais cabem todos em
uma página, a primeira página gravada em busca sem resultado, a conferência de
cada página baixada (``docs/_dev/contagem-e-conferencia.md`` > **Conferência de cada resposta**) e
o tamanho de página de cada tribunal.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

import pytest
import responses
from bs4 import BeautifulSoup
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._esaj.download import download_cjsg_pages
from juscraper.courts._esaj.schemas import InputCJSGEsajPuro
from tests._esaj.conferencia import sem_input_de_total
from tests._helpers import (
    leituras_do_corpo,
    load_sample,
    load_sample_bytes,
    params_enviados,
    relogio_do_intervalo,
    timeout_enviado,
)

BASE = "https://esaj.tjac.jus.br/"


def _baixar(tmp_path: Path, *, tipo_decisao: Literal["acordao", "monocratica"], n_pags: int) -> Path:
    return Path(
        download_cjsg_pages(
            scraper=jus.scraper("tjac", sleep_time=0),
            inp=InputCJSGEsajPuro(pesquisa="dano moral", tipo_decisao=tipo_decisao),
            body={},
            download_path=str(tmp_path),
            get_n_pags_callback=lambda _html: n_pags,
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
def test_busca_sem_resultado_guarda_a_primeira_pagina_com_os_bytes_recebidos(tmp_path):
    vazia = load_sample_bytes("tjac", "cjsg/no_results.html")
    _add(responses.POST, "resultadoCompleta.do")
    _add(responses.GET, "trocaDePagina.do", vazia)

    pasta = _baixar(tmp_path, tipo_decisao="acordao", n_pags=0)

    assert [arquivo.read_bytes() for arquivo in pasta.iterdir()] == [vazia]


def _baixar_paginas(download_path: Path, sigla: str, corpos: Mapping[int, bytes | str], **opcoes) -> Path:
    """``cjsg_download`` das páginas de ``corpos``, cada uma respondida com o corpo dado."""
    scraper = jus.scraper(sigla, download_path=str(download_path), **opcoes)
    base = scraper.BASE_URL
    responses.add(responses.POST, f"{base}cjsg/resultadoCompleta.do", body=b"<html></html>")
    for pagina, corpo in corpos.items():
        responses.add(
            responses.GET,
            f"{base}cjsg/trocaDePagina.do",
            body=corpo,
            match=[query_param_matcher({"tipoDeDecisao": "A", "pagina": str(pagina)})],
        )
    return Path(scraper.cjsg_download("dano moral", paginas=list(corpos)))


def _baixar_duas_paginas(tmp_path: Path, sigla: str, segunda: bytes | str) -> Path:
    primeira = load_sample_bytes(sigla, "cjsg/results_normal_page_01.html")
    return _baixar_paginas(tmp_path, sigla, {1: primeira, 2: segunda})


def _sem_linhas(corpo: bytes) -> str:
    """A página de resultados sem as linhas, com o input do total."""
    sopa = BeautifulSoup(corpo, "html.parser")
    for linha in sopa.select("tr.fundocinza1"):
        linha.decompose()
    return str(sopa)


_ESAJ_CJSG = ("tjac", "tjal", "tjam", "tjce", "tjms", "tjsp")


@responses.activate
@pytest.mark.parametrize("sigla", _ESAJ_CJSG)
def test_pagina_seguinte_que_repete_a_primeira_levanta(tmp_path, sigla, mocker):
    """O portal que ignora o pedido de página devolve a 1 de novo: a coleta não fica com ela duplicada."""
    relogio_do_intervalo(mocker)
    with pytest.raises(PaginaInesperadaError, match="repete os itens da página 1"):
        _baixar_duas_paginas(tmp_path, sigla, load_sample_bytes(sigla, "cjsg/results_normal_page_01.html"))


@responses.activate
@pytest.mark.parametrize("sigla", _ESAJ_CJSG)
def test_pagina_pedida_que_repete_a_primeira_levanta_sem_a_2_no_pedido(tmp_path, sigla, mocker):
    """A página 1 entra na conferência mesmo quando a seguinte pedida não é a 2."""
    relogio_do_intervalo(mocker)
    primeira = load_sample_bytes(sigla, "cjsg/results_normal_page_01.html")
    padrao = (
        rf"^{sigla.upper()}: a página 3 da busca \(https://\S+/cjsg/trocaDePagina\.do\?\S+\) "
        r"repete os itens da página 1;"
    )
    with pytest.raises(PaginaInesperadaError, match=padrao):
        _baixar_paginas(tmp_path, sigla, {1: primeira, 3: primeira})


@responses.activate
def test_pagina_seguinte_sem_linhas_dentro_do_total_levanta(tmp_path, mocker):
    relogio_do_intervalo(mocker)
    segunda = _sem_linhas(load_sample_bytes("tjac", "cjsg/results_normal_page_02.html"))
    padrao = (
        r"^TJAC: a página 2 da busca veio sem acórdãos \(https://\S+\), mas deveria trazer acórdãos, "
        r"porque está dentro do total de 697 páginas\."
        # A nota (que o ``match`` do pytest lê) aponta a pasta com a página 1.
        r"\nOs arquivos baixados ficaram em \S+\.$"
    )
    with pytest.raises(PaginaInesperadaError, match=padrao):
        _baixar_duas_paginas(tmp_path, "tjac", segunda)


@responses.activate
@pytest.mark.parametrize(
    ("primeira", "mensagem"),
    [
        (
            lambda: _sem_linhas(load_sample_bytes("tjac", "cjsg/results_normal_page_01.html")),
            r"^TJAC: a página 1 da busca veio sem resultados, mas deveria trazer resultados, "
            r"porque a busca tem 13929 resultados\.$",
        ),
        (
            lambda: sem_input_de_total(
                load_sample("tjac", "cjsg/results_normal_page_01.html").replace("Resultados", "Itens")
            ),
            r"^TJAC\b.*não traz a contagem",
        ),
    ],
    ids=["sem_linhas", "sem_contagem"],
)
def test_primeira_pagina_fora_do_formato_levanta_com_o_nome_do_tribunal(tmp_path, primeira, mensagem):
    with pytest.raises(PaginaInesperadaError, match=mensagem):
        _baixar_paginas(tmp_path, "tjac", {1: primeira()})


@responses.activate
def test_grava_os_bytes_recebidos_em_pasta_com_carimbo_dentro_de_cjsg(tmp_path, mocker):
    """Cada página vai, com os bytes da resposta, para ``<download_path>/cjsg/<AAAAMMDDhhmmss>_<sufixo>``.

    O ``download_path`` ainda não existe, nem a pasta acima dele.
    """
    relogio_do_intervalo(mocker)
    destino = tmp_path / "coletas" / "tjac"
    corpos = {int(pagina): corpo for pagina, corpo in _paginas_reais().items()}

    pasta = _baixar_paginas(destino, "tjac", corpos)

    assert pasta.parent == destino / "cjsg"
    assert re.fullmatch(r"\d{14}_\w+", pasta.name)
    assert {arquivo.name: arquivo.read_bytes() for arquivo in pasta.iterdir()} == {
        "cjsg_00001.html": corpos[1],
        "cjsg_00002.html": corpos[2],
    }


@responses.activate
@pytest.mark.parametrize("sigla", _ESAJ_CJSG)
def test_pedidos_do_cjsg_usam_o_perfil_cjsg_e_mandam_accept_e_referer(tmp_path, sigla, mocker):
    relogio_do_intervalo(mocker)
    corpos = {pagina: load_sample_bytes(sigla, f"cjsg/results_normal_page_0{pagina}.html") for pagina in (1, 2)}

    _baixar_paginas(tmp_path, sigla, corpos, politica={"cjsg": {"timeout": 7}})

    assert [timeout_enviado(chamada.request) for chamada in responses.calls] == [7, 7, 7]
    gets = [chamada.request for chamada in responses.calls if chamada.request.method == "GET"]
    link = f"{jus.scraper(sigla).BASE_URL}cjsg/resultadoCompleta.do"
    assert [(get.headers["Accept"], get.headers["Referer"]) for get in gets] == [
        ("text/html; charset=latin1;", link)
    ] * 2


@responses.activate
@pytest.mark.parametrize(("sigla", "pausa"), [*((sigla, 1.0) for sigla in _ESAJ_CJSG[:-1]), ("tjsp", 0.5)])
def test_pausa_antes_de_cada_get_e_o_sleep_time_padrao_do_raspador(tmp_path, sigla, pausa, mocker):
    """Uma pausa entre o POST e o GET da página 1 e outra antes da página 2, do ``sleep_time`` documentado."""
    pausas = relogio_do_intervalo(mocker)
    corpos = {pagina: load_sample_bytes(sigla, f"cjsg/results_normal_page_0{pagina}.html") for pagina in (1, 2)}

    _baixar_paginas(tmp_path, sigla, corpos)

    assert pausas == [pausa, pausa]


@responses.activate
@pytest.mark.parametrize("sigla", _ESAJ_CJSG)
def test_pagina_seguinte_que_nao_e_de_resultados_levanta(tmp_path, sigla, mocker):
    """A resposta do formulário (sem o input de total) no lugar da página 2 não vira página vazia."""
    relogio_do_intervalo(mocker)
    with pytest.raises(PaginaInesperadaError, match="não é uma página de resultados"):
        _baixar_duas_paginas(tmp_path, sigla, load_sample_bytes(sigla, "cjsg/post_initial.html"))


@responses.activate
@pytest.mark.parametrize("sigla", _ESAJ_CJSG)
def test_paginas_1_e_2_reais_passam_na_conferencia(tmp_path, sigla, mocker):
    relogio_do_intervalo(mocker)
    pasta = _baixar_duas_paginas(tmp_path, sigla, load_sample_bytes(sigla, "cjsg/results_normal_page_02.html"))
    assert sorted(arquivo.name for arquivo in pasta.iterdir()) == ["cjsg_00001.html", "cjsg_00002.html"]


@responses.activate
@pytest.mark.parametrize(("sigla", "paginas_esperadas"), [("tjac", 2), ("tjam", 3), ("tjms", 1)])
def test_total_de_paginas_usa_o_tamanho_de_pagina_do_tribunal(tmp_path, sigla, paginas_esperadas, mocker):
    """25 resultados: 2 páginas de 20 no TJAC, 3 de 10 no TJAM e 1 de 100 no TJMS.

    Com 20 fixo, o TJAM baixava só metade das páginas, e o TJMS pedia páginas
    além do fim, que o portal devolve vazias.
    """
    relogio_do_intervalo(mocker)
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


@responses.activate
def test_primeira_pagina_e_lida_uma_vez_para_a_contagem_e_a_conferencia(tmp_path, mocker):
    """O total de páginas e a conferência da página 1 saem da mesma leitura do HTML."""
    paginas = _paginas_reais()
    leituras = leituras_do_corpo(mocker, paginas["1"], "latin1")
    _add(responses.POST, "resultadoCompleta.do")
    for pagina, corpo in paginas.items():
        aba = query_param_matcher({"tipoDeDecisao": "A", "pagina": pagina})
        _add(responses.GET, "trocaDePagina.do", corpo, match=[aba])

    pasta = jus.scraper("tjac", sleep_time=0, download_path=str(tmp_path)).cjsg_download("dano moral", paginas=[1, 2])

    assert len(list(Path(pasta).iterdir())) == 2
    assert len(leituras) == 1
