"""Offline contract tests for TJSC cjsg.

TJSC is dual-URL: page 1 hits ``listar_resultados``; page 2+ hit
``ajax_paginar_resultado``. The contract mocks each URL explicitly and
asserts the form body sent on each page.
"""
import pandas as pd
import pytest
import requests
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.courts.tjsc.download import SEARCH_URL
from tests.tjsc._cjsg_contract import _add_page

# Page 1 (``listar_resultados``) emits ``ORGAO JULGADOR`` per hit; the AJAX
# paginator (``ajax_paginar_resultado``) does not. Pandas concat takes the
# union of columns, so ``orgao_julgador`` is in ``df.columns`` even after
# multi-page joins (NaN for AJAX rows). Both endpoints emit ``DECISÃO``
# before ``EMENTA``; the parser must keep ``decisao`` as its own column
# instead of letting the later ``EMENTA`` overwrite it.
CJSG_PAGE1_FIELDS = {
    "processo", "relator", "orgao_julgador",
    "data_julgamento", "data_publicacao", "ementa", "decisao",
}
# Subset emitted by AJAX hits (no ``orgao_julgador``); kept for documentation.


@responses.activate
def test_cjsg_decodifica_pelo_charset_declarado_pelo_portal(mocker):
    """As páginas da paginação AJAX saem em ISO-8859-1, como o portal declara.

    No ``results_normal_page_02.html``, o palpite de ``apparent_encoding`` é
    windows-1250, que lê o byte de "ã" como "ă" ("Apelaçăo").
    """
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.html")

    df = jus.scraper("tjsc").cjsg("dano moral", paginas=range(1, 3))

    assert "Apelação" in df["classe"].iloc[10:].tolist()
    assert "ă" not in df[["classe", "ementa", "relator"]].to_string()


@responses.activate
def test_cjsg_processo_sem_o_sufixo_do_eproc(mocker):
    """O número do processo sai sem o ``/TJSC`` ou ``/SC`` do link do eproc."""
    mocker.patch("time.sleep")
    _add_page("plano saude paciente doenca rara", 1, "cjsg/single_page.html")

    df = jus.scraper("tjsc").cjsg("plano saude paciente doenca rara", paginas=1)

    # The eproc link text is "<number>/TJSC" or "<number>/SC", including legacy
    # non-CNJ numbers such as "0000.20.13.007510-0/TJSC"; the suffix must not
    # leak into ``processo``.
    assert not df["processo"].str.contains("/").any()


@responses.activate
def test_cjsg_paginas_none_descobre_via_html(mocker):
    r"""``paginas=None`` exercises ``_contagem`` against the HTML.

    The ``single_page`` sample contains "9 documentos encontrados", which
    the regex ``(\d+)\s*documentos?\s*encontrados?`` resolves to 1 page
    (9 is less than a page). Only one request must hit the wire.
    """
    mocker.patch("time.sleep")
    _add_page("plano saude paciente doenca rara", 1, "cjsg/single_page.html")

    df = jus.scraper("tjsc").cjsg("plano saude paciente doenca rara", paginas=None)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_PAGE1_FIELDS
    assert len(df) > 0
    assert len(responses.calls) == 1
    assert responses.calls[0].request.url == SEARCH_URL


@responses.activate(registry=OrderedRegistry)
def test_cjsg_retenta_conexao_derrubada_pelo_portal(mocker):
    """Conexão derrubada pelo portal ganha nova tentativa, como no TJRS.

    O portal reseta às vezes a conexão keep-alive reaproveitada (15/11/2026: 5
    de 18 pedidos em sequência rápida na mesma sessão). Sem nova tentativa, a
    terceira busca seguida de uma instância caía com ``ConnectionError``.
    """
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=requests.ConnectionError(ConnectionResetError(54, "Connection reset by peer")),
    )
    _add_page("plano saude paciente doenca rara", 1, "cjsg/single_page.html")

    df = jus.scraper("tjsc").cjsg("plano saude paciente doenca rara", paginas=1)

    assert len(df) > 0
    assert len(responses.calls) == 2


@responses.activate(registry=OrderedRegistry)
def test_cjsg_retenta_a_busca_que_o_portal_deixa_sem_resposta(mocker):
    """Em 26/12/2026, 2 de cerca de 50 buscas ficaram 60 segundos em silêncio; repetida, uma veio em 0,7 s."""
    mocker.patch("time.sleep")
    responses.add(responses.POST, SEARCH_URL, body=requests.ReadTimeout("Read timed out."))
    _add_page("plano saude paciente doenca rara", 1, "cjsg/single_page.html")

    df = jus.scraper("tjsc").cjsg("plano saude paciente doenca rara", paginas=1)

    assert len(df) > 0
    assert len(responses.calls) == 2


@responses.activate
def test_cjsg_conexao_derrubada_em_todas_as_tentativas_sobe_o_erro(mocker):
    """Persistindo a queda, o ``ConnectionError`` sobe; ``politica=`` ajusta as tentativas."""
    mocker.patch("time.sleep")
    responses.add(responses.POST, SEARCH_URL, body=requests.ConnectionError("reset"))

    scraper = jus.scraper("tjsc", politica={"cjsg": {"max_retries": 2}})
    with pytest.raises(requests.ConnectionError):
        scraper.cjsg_download("direito", paginas=1)

    assert len(responses.calls) == 2
