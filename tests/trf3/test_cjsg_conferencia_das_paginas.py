"""Conferência de cada página do ``cjsg`` do TRF3 e o contexto do erro que ela levanta.

O fluxo é o do ``cjsg`` público, com o ``responses`` servindo os samples reais
(``tests/trf3/_cjsg_mock.py``). Além do tipo da exceção, os testes conferem os
atributos públicos dela (``tribunal``, ``etapa``, ``pagina`` e ``url`` de
:class:`~juscraper.core.exceptions.PaginaInesperadaError`, ``tribunal`` e
``url`` de :class:`~juscraper.core.exceptions.BotChallengeBlockedError`), que
dizem a quem a recebe em que página e em que endereço a busca parou. Da
página 2 em diante o erro chega como causa do ``ColetaParcialError``.
"""

from __future__ import annotations

import re

import pytest
import responses
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError, PaginaInesperadaError
from juscraper.courts.trf3.cjsg_download import BASE_URL, INDEX_URL, PAGE_URL, SEARCH_URL
from tests._helpers import load_sample_bytes
from tests.trf3._cjsg_mock import FIRST_PAGE_URL, HTML, add_page, add_search, corpo_busca, sample

URL_PAGINA_1 = FIRST_PAGE_URL + "?np=0"
URL_PAGINA_2 = PAGE_URL + "?np=2"
ACCESS_DENIED = (
    b"<HTML><HEAD><TITLE>Access Denied</TITLE></HEAD><BODY><H1>Access Denied</H1>"
    b" Reference&#32;&#35;18&#46;27f62917&#46;1779623119&#46;a59b1f4c</BODY></HTML>"
)


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    mocker.patch("time.sleep")


def _causa_na_pagina_2() -> BaseException:
    with pytest.raises(ColetaParcialError) as exc_info:
        jus.scraper("trf3").cjsg("medicamento", paginas=range(1, 3))
    causa = exc_info.value.__cause__
    assert causa is not None
    return causa


@responses.activate(registry=OrderedRegistry)
def test_primeira_pagina_menor_que_o_tamanho_pedido_levanta() -> None:
    """Com 30 por página e 591 resultados, a página 1 de 10 documentos quer dizer que o portal ignorou o tamanho."""
    add_search(corpo_busca(txtPesquisaLivre="medicamento", opcaoQtdePagina="30"), "results_normal_page_01.html")

    with pytest.raises(PaginaInesperadaError) as exc_info:
        jus.scraper("trf3").cjsg("medicamento", paginas=1, tamanho_pagina=30)

    erro = exc_info.value
    assert (erro.tribunal, erro.etapa, erro.pagina, erro.url) == ("TRF3", "contagem", 1, URL_PAGINA_1)


@responses.activate(registry=OrderedRegistry)
def test_pagina_2_igual_a_1_levanta_como_repetida() -> None:
    """O portal que ignora ``np`` e devolve a página 1 no lugar da 2 não duplica documentos."""
    add_search(corpo_busca(txtPesquisaLivre="medicamento"), "results_normal_page_01.html")
    add_page(2, "results_normal_page_01.html")

    causa = _causa_na_pagina_2()

    assert isinstance(causa, PaginaInesperadaError)
    assert (causa.tribunal, causa.etapa, causa.pagina, causa.url) == ("TRF3", "paginação", 2, URL_PAGINA_2)


@responses.activate(registry=OrderedRegistry)
def test_mesmos_processos_em_outra_posicao_da_busca_nao_sao_repeticao() -> None:
    """Documentos dos mesmos processos com outro contador ``i/TOTAL)`` são outros documentos.

    Um processo tem vários documentos na busca (``single_page.html`` traz dois
    do mesmo processo); o contador é a posição de cada um na busca inteira.
    """
    pagina_1 = sample("results_normal_page_01.html").decode("utf-8")
    pagina_2 = re.sub(
        r'(<span class="contagem">\s*)(\d+)/591\)',
        lambda m: f"{m.group(1)}{int(m.group(2)) + 10}/591)",
        pagina_1,
    )
    assert pagina_2 != pagina_1
    add_search(corpo_busca(txtPesquisaLivre="medicamento"), "results_normal_page_01.html")
    responses.add(
        responses.GET,
        PAGE_URL,
        body=pagina_2.encode("utf-8"),
        content_type=HTML,
        match=[query_param_matcher({"np": "2"})],
    )

    df = jus.scraper("trf3").cjsg("medicamento", paginas=range(1, 3))

    assert len(df) == 20


@responses.activate(registry=OrderedRegistry)
def test_pagina_1_que_nao_e_a_lista_aponta_a_pagina_1() -> None:
    """O formulário no lugar da página 1 levanta com ``pagina=1`` e a URL da resposta."""
    add_search(corpo_busca(txtPesquisaLivre="medicamento"), "index_acordaos.html")

    with pytest.raises(PaginaInesperadaError) as exc_info:
        jus.scraper("trf3").cjsg("medicamento", paginas=1)

    assert (exc_info.value.tribunal, exc_info.value.pagina, exc_info.value.url) == ("TRF3", 1, URL_PAGINA_1)


@responses.activate(registry=OrderedRegistry)
def test_pagina_2_que_nao_e_a_lista_aponta_a_pagina_2() -> None:
    """O formulário no lugar da página 2 levanta com ``pagina=2``, não com a página 1."""
    add_search(corpo_busca(txtPesquisaLivre="medicamento"), "results_normal_page_01.html")
    add_page(2, "index_acordaos.html")

    causa = _causa_na_pagina_2()

    assert isinstance(causa, PaginaInesperadaError)
    assert (causa.pagina, causa.url) == (2, URL_PAGINA_2)


@responses.activate(registry=OrderedRegistry)
def test_sessao_expirada_traz_a_url_da_resposta() -> None:
    """O redirecionamento para ``Home/SessaoExpirada`` levanta com essa URL no erro."""
    responses.add(responses.GET, INDEX_URL.format(indice=0), body=sample("index_acordaos.html"), content_type=HTML)
    responses.add(
        responses.POST,
        SEARCH_URL,
        status=302,
        headers={"Location": "/jurisprudencia/Home/SessaoExpirada"},
    )
    responses.add(responses.GET, BASE_URL + "Home/SessaoExpirada", body=b"<html></html>", content_type=HTML)

    with pytest.raises(PaginaInesperadaError) as exc_info:
        jus.scraper("trf3").cjsg("medicamento", paginas=1)

    assert exc_info.value.url == BASE_URL + "Home/SessaoExpirada"


@pytest.mark.parametrize(
    "corpo",
    [ACCESS_DENIED, load_sample_bytes("trf3", "cpopg/akamai_403.html")],
    ids=["access_denied", "sensor"],
)
@responses.activate(registry=OrderedRegistry)
def test_bloqueio_akamai_na_pagina_2_levanta_bot_challenge(corpo: bytes) -> None:
    """O 403 do Akamai na página 2 é bloqueio do TRF3 naquela URL, não erro HTTP comum a retentar."""
    add_search(corpo_busca(txtPesquisaLivre="medicamento"), "results_normal_page_01.html")
    responses.add(
        responses.GET,
        PAGE_URL,
        status=403,
        body=corpo,
        content_type=HTML,
        match=[query_param_matcher({"np": "2"})],
    )

    causa = _causa_na_pagina_2()

    assert isinstance(causa, BotChallengeBlockedError)
    assert (causa.tribunal, causa.url) == ("TRF3", URL_PAGINA_2)
    assert len(responses.calls) == 4
