"""Offline contract tests for TJPR cjsg.

TJPR's flow:

1. ``GET /jurisprudencia/`` lands ``JSESSIONID`` in the session cookie
   jar (the scraper hits this endpoint once per ``cjsg`` call, in
   ``cjsg_download``).
2. ``POST /jurisprudencia/publico/pesquisa.do?actionType=pesquisar``
   per page (``pageNumber``, 1-based, ``pageSize=50``: the portal always
   returns 50 rows, and a smaller ``pageSize`` only inflates the "Última" link).
3. For each row whose ementa is truncated with "Leia mais...", an
   extra ``GET visualizarDecisao.do?actionType=exibirTextoCompleto&idProcesso=...``
   is issued by ``cjsg_parse``.

The contract registers a single response for each kind of request;
``responses`` reuses registered responses across calls by default, so
the ementa GETs (×N) all share one fixture.
"""
import re

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjpr.download import VISUALIZAR_URL, build_cjsg_form_body
from juscraper.courts.tjpr.schemas import InputCJSGTJPR
from tests._helpers import chamadas_para, load_sample, query_param_subset_matcher, url_enviada
from tests.tjpr._helpers import SEARCH_URL, add_ementa_completa, add_home, add_search_page

CJSG_MIN_COLUMNS = {"processo", "orgao_julgador", "relator", "data_julgamento", "ementa"}


@responses.activate
def test_cjsg_typical_com_paginacao(mocker):
    """Two-page query exercises ``pageNumber=1`` and ``pageNumber=2``."""
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_search_page("dano moral", 2, "cjsg/results_normal_page_02.html")
    add_ementa_completa()

    df = jus.scraper("tjpr").cjsg("dano moral", paginas=range(1, 3))

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    # 50 linhas por página, das quais 10 são da Corte IDH e ficam de fora.
    assert len(df) == 80
    assert df["processo"].notna().all(), "processo nulo em alguma linha"
    # Nestes samples, só as linhas da Corte IDH vinham sem processo.
    assert (df["processo"] != "").all(), "processo vazio: linha da Corte IDH no resultado?"
    assert df["processo"].nunique() > 1, (
        "todos os processos iguais — paginação suspeita"
    )
    # A ementa completa vem de ``visualizarDecisao.do``; ``pesquisa.do``
    # devolvia a página do portal, com o menu da intranet no lugar da ementa.
    assert not df["ementa"].str.contains("Intranet|Leia mais|Erro ao buscar").any()
    # A nota do portal sobre onde o termo apareceu não faz parte da ementa.
    assert not df["ementa"].str.contains("A expressão foi encontrada").any()
    # O destaque ``<span class='high'>DANO</span>S`` não parte a palavra.
    assert df["ementa"].str.contains("INDENIZAÇÃO POR DANOS MORAIS. SERVIÇOS BANCÁRIOS").any()
    assert not df["ementa"].str.contains("DANO\nS", regex=False).any()


@responses.activate
def test_cjsg_single_page(mocker):
    """Busca real de página única ("quilombola", 5 resultados judiciais)."""
    mocker.patch("time.sleep")
    add_home()
    add_search_page("quilombola", 1, "cjsg/single_page.html")
    add_ementa_completa()

    df = jus.scraper("tjpr").cjsg("quilombola", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) == 5
    assert df["processo"].notna().all(), "processo nulo em alguma linha"
    # Nestes samples, só as linhas da Corte IDH vinham sem processo.
    assert (df["processo"] != "").all(), "processo vazio: linha da Corte IDH no resultado?"


@responses.activate
def test_cjsg_paginas_none_pagina_unica_baixa_so_a_primeira(mocker):
    """``paginas=None`` numa busca de página única lê "Última" desativada e para na página 1.

    Além da home e da página 1, as únicas requisições são os GETs de ementa
    completa das linhas com "Leia mais...", que ``cjsg_parse`` dispara.
    """
    mocker.patch("time.sleep")
    add_home()
    add_search_page("quilombola", 1, "cjsg/single_page.html")
    add_ementa_completa()

    df = jus.scraper("tjpr").cjsg("quilombola", paginas=None)

    assert len(df) == 5
    busca = [call for call in responses.calls if "exibirTextoCompleto" not in url_enviada(call.request)]
    assert [call.request.method for call in busca] == ["GET", "POST"]


@responses.activate
def test_cjsg_paginas_none_sem_contagem_levanta(mocker):
    """Primeira página sem a contagem de registros não informa o total: levanta, nunca estima.

    A contagem "N registro(s) encontrado(s)" é a fonte do total; sem ela,
    ``paginas=None`` baixava uma página só em silêncio. O erro sai depois da
    home e da primeira página, antes de qualquer outra.
    """
    mocker.patch("time.sleep")
    add_home()
    contagem = re.compile(r"[0-9]+ registro\(s\) encontrado\(s\)")
    html = load_sample("tjpr", "cjsg/results_normal_page_01.html")
    assert len(contagem.findall(html)) == 2
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=contagem.sub("", html),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[
            query_param_subset_matcher({"actionType": "pesquisar"}),
            urlencoded_params_matcher(
                build_cjsg_form_body(InputCJSGTJPR(pesquisa="dano moral"), page=1), allow_blank=True,
            ),
        ],
    )

    with pytest.raises(ValueError, match="não traz a contagem"):
        jus.scraper("tjpr").cjsg("dano moral", paginas=None)

    assert len(responses.calls) == 2


@responses.activate
def test_cjsg_no_results(mocker):
    """Zero-hit query returns an empty DataFrame."""
    mocker.patch("time.sleep")
    add_home()
    add_search_page("juscraper_probe_zero_hits_xyzqwe", 1, "cjsg/no_results.html")

    df = jus.scraper("tjpr").cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert df.empty


@responses.activate
def test_cjsg_ementa_completa_5xx_persistente(mocker):
    """Falha persistente no fetch da ementa-completa nao derruba o DataFrame.

    Quando o GET ``visualizarDecisao.do?actionType=exibirTextoCompleto`` devolve 5xx em todas as
    tentativas, ``HTTPScraper._request_with_retry`` levanta
    ``RetryExhaustedError``. O ``try/except`` row-level em ``cjsg_parse``
    deve capturar essa excecao (alem de ``requests.RequestException``) para
    preservar a degradacao graciosa: o DataFrame retorna com todas as rows
    parseadas e a ementa truncada ganha o sufixo ``[Erro ao buscar ementa
    completa: ...]`` apenas nas linhas afetadas. Cobre o gap entre o regime
    antigo (``session.get(...).raise_for_status()`` -> ``HTTPError`` =
    ``RequestException``, capturada) e o novo regime via ``HTTPScraper``
    (``RetryExhaustedError``, que **nao** herda de ``RequestException``).
    """
    mocker.patch("time.sleep")
    add_home()
    add_search_page("quilombola", 1, "cjsg/single_page.html")
    responses.add(
        responses.GET,
        VISUALIZAR_URL,
        body="<html>upstream error</html>",
        status=503,
        content_type="text/html; charset=UTF-8",
        match=[query_param_subset_matcher({"actionType": "exibirTextoCompleto"})],
    )

    df = jus.scraper("tjpr").cjsg("quilombola", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0, "DataFrame vazio — fetch da ementa-completa quebrou o parse inteiro"
    erros = df["ementa"].astype(str).str.contains(
        r"\[Erro ao buscar ementa completa", regex=True, na=False
    )
    assert erros.any(), (
        "nenhuma linha recebeu o sufixo de erro — fixture nao acionou o "
        "fallback de ementa-completa (verificar 'Leia mais...' no sample)"
    )


def test_build_cjsg_form_body_envia_page_size_50():
    """O portal devolve 50 linhas por página e desenha o link "Última" com o ``pageSize`` enviado.

    Literal de propósito: os matchers dos outros contratos usam o próprio
    ``build_cjsg_form_body`` como valor esperado e não pegariam a volta do
    ``pageSize=10``, que inflava o link 5 vezes.
    """
    assert build_cjsg_form_body(InputCJSGTJPR(pesquisa="dano moral"), page=1)["pageSize"] == "50"


def _pagina_que_estoura_o_prazo(pesquisa: str, pagina: int) -> None:
    """Registra a home, a página 1 (se a falha é depois dela) e o prazo estourado em ``pagina``."""
    add_home()
    if pagina > 1:
        add_search_page(pesquisa, 1, "cjsg/results_normal_page_01.html")
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=requests.ReadTimeout("prazo estourado"),
        match=[urlencoded_params_matcher(
            build_cjsg_form_body(InputCJSGTJPR(pesquisa=pesquisa), page=pagina), allow_blank=True,
        )],
    )


@responses.activate
def test_cjsg_pagina_que_falha_levanta_coleta_parcial_com_as_anteriores():
    """A página 2 estoura o prazo: a 1 não se perde, e a 3 não é pedida (como no TJMG e no TJTO)."""
    _pagina_que_estoura_o_prazo("dano moral", 2)

    with pytest.raises(ColetaParcialError, match=r"a página 2 falhou.*faltam as páginas \[2, 3\],") as info:
        jus.scraper("tjpr").cjsg("dano moral", paginas=range(1, 4))

    erro = info.value
    assert isinstance(erro.__cause__, requests.ReadTimeout)
    assert [type(falha[2]) for falha in erro.falhas] == [requests.ReadTimeout]
    # As 40 linhas do TJ da página 1. O parcial é lido sem requisição: nenhuma
    # ementa completa é pedida ao portal que acabou de falhar (home + 2 buscas).
    assert len(erro.resultado) == 40
    assert set(erro.resultado.columns) >= CJSG_MIN_COLUMNS
    assert erro.resultado["ementa"].str.len().gt(0).all()
    assert not erro.resultado["ementa"].str.contains("Erro ao buscar").any()
    assert [chamada.request.method for chamada in responses.calls] == ["GET", "POST", "POST"]


@responses.activate
def test_cjsg_coleta_parcial_respeita_incluir_corte_idh():
    _pagina_que_estoura_o_prazo("dano moral", 2)

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpr").cjsg("dano moral", paginas=2, incluir_corte_idh=True)

    assert len(info.value.resultado) == 50
    assert set(info.value.resultado["fonte"]) == {"TJPR", "Corte IDH"}
    assert not info.value.resultado["ementa"].str.contains("Erro ao buscar").any()


@responses.activate
def test_cjsg_paginas_none_falha_depois_da_primeira_levanta_coleta_parcial():
    _pagina_que_estoura_o_prazo("dano moral", 2)

    with pytest.raises(ColetaParcialError, match=r"faltam as páginas range\(2, \d+\),") as info:
        jus.scraper("tjpr").cjsg("dano moral")

    assert len(info.value.resultado) == 40


@responses.activate
def test_cjsg_download_pagina_que_falha_levanta_coleta_parcial():
    _pagina_que_estoura_o_prazo("dano moral", 2)

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpr").cjsg_download("dano moral", paginas=2)

    assert len(info.value.resultado) == 40


@responses.activate
def test_cjsg_falha_na_primeira_pagina_levanta_a_excecao_original():
    _pagina_que_estoura_o_prazo("dano moral", 1)

    with pytest.raises(requests.ReadTimeout):
        jus.scraper("tjpr").cjsg("dano moral", paginas=2)


@responses.activate
def test_cjsg_pagina_repetida_sai_uma_vez(mocker):
    """A página pedida duas vezes sai num pedido só."""
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 2, "cjsg/results_normal_page_02.html")

    brutos = jus.scraper("tjpr").cjsg_download("dano moral", paginas=[2, 2])

    assert len(brutos) == 1
    assert len(chamadas_para(SEARCH_URL)) == 1


@responses.activate
def test_cjsg_paginas_explicitas_cortadas_ao_total(caplog):
    """O total vem da menor página pedida também com ``paginas`` explícito: a além dele não é pedida.

    A página 1 do sample tem 410.614 registros, 50 por página: 8.213 páginas.
    """
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")

    with caplog.at_level("WARNING", logger="juscraper.tjpr"):
        brutos = jus.scraper("tjpr").cjsg_download("dano moral", paginas=[9000, 1])

    assert len(brutos) == 1
    assert len(chamadas_para(SEARCH_URL)) == 1
    assert "TJPR: página 9000 fora do intervalo 1-8213" in caplog.text


# --- Conferência de cada resposta (docs/_dev/contagem-e-conferencia.md > Conferência de cada resposta) ---


@pytest.mark.parametrize(
    ("pagina_2", "mensagem"),
    [
        # A página da intranet no lugar da busca.
        ("cjsg/pagina_intranet.html", "não é a página de resultados"),
        # "0 registro(s) encontrado(s)" dentro do total de 8213 páginas.
        ("cjsg/no_results.html", "deveria trazer linhas"),
        # O portal ignorou ``pageNumber`` e devolveu a página 1.
        ("cjsg/results_normal_page_01.html", "repete os itens da página 1"),
    ],
)
@responses.activate
def test_cjsg_pagina_2_reprovada_guarda_a_pagina_1(mocker, pagina_2, mensagem):
    """A página 2 que não passa na conferência é uma falha como a HTTP: a 1 fica no parcial.

    Antes, as três entravam no resultado: a intranet e a vazia como páginas
    sem linhas, a repetida como página nova.
    """
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_search_page("dano moral", 2, pagina_2)

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpr").cjsg_download("dano moral", paginas=range(1, 3))

    causa = info.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert mensagem in str(causa)
    assert causa.pagina == 2
    assert len(info.value.resultado) == 40


@responses.activate
def test_cjsg_pagina_1_que_nao_e_a_de_resultados_levanta(mocker):
    """A página da intranet no lugar da página 1: antes, a contagem ausente levantava ``ValueError`` genérico."""
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/pagina_intranet.html")

    with pytest.raises(PaginaInesperadaError, match="não é a página de resultados") as info:
        jus.scraper("tjpr").cjsg("dano moral", paginas=1)

    assert info.value.pagina == 1


def test_cjsg_parse_da_pagina_da_intranet_levanta_como_o_download():
    """O ``cjsg_parse`` sobre a página da intranet salva levanta o erro do download, e não devolve busca vazia."""
    with pytest.raises(PaginaInesperadaError, match="não é a página de resultados"):
        jus.scraper("tjpr").cjsg_parse([load_sample("tjpr", "cjsg/pagina_intranet.html")])
