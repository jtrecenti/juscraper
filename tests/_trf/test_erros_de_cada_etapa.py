"""O erro de cada etapa da consulta pública da família ``_trf``: tipo e contexto.

``PaginaInesperadaError`` e ``SessaoExpiradaError`` guardam ``tribunal``,
``etapa``, ``pagina`` e ``url`` (atributos documentados na exceção), e são eles
que dizem ao usuário onde a coleta parou. Os samples são respostas reais do
TRF5; cada mudança feita em memória está no teste.
"""

from __future__ import annotations

import pytest
import responses

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._trf.download import (
    DETAIL_PATH,
    DOCUMENTOS,
    LISTVIEW_PATH,
    MOVIMENTACOES,
    SessaoExpiradaError,
    ca_da_busca,
    com_paginas_extras,
    fetch_detail,
    fetch_documento,
    fetch_form,
    paginacao_da_tabela,
    submit_search,
)
from juscraper.courts.trf5.client import TRF5Scraper
from tests._helpers import load_sample_bytes, relogio_do_intervalo
from tests._trf._samples import cpopg_html
from tests.trf5.test_cpopg_pecas_contract import _peca_redirecionada_ao_login

BASE = TRF5Scraper.BASE_URL
LIST_URL = BASE + LISTVIEW_PATH
DETAIL_URL = BASE + DETAIL_PATH


def _contexto(exc: PaginaInesperadaError) -> tuple[str, str, int | None, str | None]:
    return exc.tribunal, exc.etapa, exc.pagina, exc.url


# --- respostas de outra página ------------------------------------------------


@responses.activate
def test_formulario_que_nao_e_o_formulario_diz_tribunal_etapa_e_url() -> None:
    """O ``GET`` do formulário que volta com o "Acesso negado!" levanta com a URL pedida."""
    responses.add(responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/detail_acesso_negado.html"))

    with pytest.raises(PaginaInesperadaError) as exc_info:
        fetch_form(TRF5Scraper(sleep_time=0), BASE)

    assert type(exc_info.value) is PaginaInesperadaError
    assert _contexto(exc_info.value) == ("TRF5", "formulário de busca", None, LIST_URL)


@responses.activate
def test_busca_com_sessao_expirada_diz_tribunal_etapa_e_url() -> None:
    """A busca que volta como o redirecionamento para o login levanta ``SessaoExpiradaError`` com o contexto."""
    responses.add(responses.POST, LIST_URL, body=load_sample_bytes("trf5", "cpopg/search_sessao_expirada.html"))

    with pytest.raises(SessaoExpiradaError) as exc_info:
        submit_search(TRF5Scraper(sleep_time=0), BASE, {"AJAXREQUEST": "_viewRoot"})

    assert _contexto(exc_info.value) == ("TRF5", "busca", None, LIST_URL)


@responses.activate
def test_detalhe_com_acesso_negado_diz_tribunal_etapa_e_url() -> None:
    """O detalhe com o token ``ca`` vencido levanta com a URL do detalhe pedido, sem virar sessão expirada."""
    responses.add(responses.GET, DETAIL_URL, body=load_sample_bytes("trf5", "cpopg/detail_acesso_negado.html"))

    with pytest.raises(PaginaInesperadaError) as exc_info:
        fetch_detail(TRF5Scraper(sleep_time=0), BASE, "abc123")

    assert type(exc_info.value) is PaginaInesperadaError
    assert _contexto(exc_info.value) == ("TRF5", "detalhe", None, DETAIL_URL + "?ca=abc123")


@responses.activate
def test_peca_redirecionada_ao_login_diz_tribunal_etapa_e_url() -> None:
    """A peça redirecionada pelo ``login.seam`` ao formulário levanta ``SessaoExpiradaError`` com a URL final."""
    _peca_redirecionada_ao_login()

    with pytest.raises(SessaoExpiradaError) as exc_info:
        fetch_documento(TRF5Scraper(sleep_time=0), BASE, "abc123", "145557160")

    assert _contexto(exc_info.value) == ("TRF5", "peça", None, LIST_URL)


@responses.activate
def test_pagina_2_que_nao_e_pagina_da_tabela_diz_a_pagina() -> None:
    """A página 2 das movimentações que volta como outra página levanta com ``pagina=2``."""
    responses.add(responses.POST, DETAIL_URL, body=load_sample_bytes("trf5", "cpopg/detail_acesso_negado.html"))

    with pytest.raises(PaginaInesperadaError) as exc_info:
        com_paginas_extras(TRF5Scraper(sleep_time=0), cpopg_html("trf5", "detail_paginated.html"), MOVIMENTACOES, "ca")

    assert type(exc_info.value) is PaginaInesperadaError
    assert _contexto(exc_info.value) == ("TRF5", "página de movimentações", 2, None)


# --- corpo da tabela da busca -------------------------------------------------


def test_busca_sem_o_corpo_da_tabela_levanta() -> None:
    """A tabela de processos sem o ``<tbody>`` esperado (markup novo) não vira processo ausente."""
    html = cpopg_html("trf5", "search_one_result.html", "utf-8").replace('id="fPP:processosTable:tb"', 'id="outro"')

    with pytest.raises(PaginaInesperadaError) as exc_info:
        ca_da_busca(html, "TRF5")

    assert (exc_info.value.tribunal, exc_info.value.etapa) == ("TRF5", "busca")


def test_busca_cortada_antes_do_fim_da_tabela_levanta() -> None:
    """A resposta que termina antes do ``</tbody>`` da tabela de processos levanta, em vez de ler o resto."""
    html = cpopg_html("trf5", "search_one_result.html", "utf-8")
    html = html[: html.index("</tbody>", html.index('id="fPP:processosTable:tb"'))]

    with pytest.raises(PaginaInesperadaError):
        ca_da_busca(html, "TRF5")


# --- contagem e paginador das tabelas do detalhe ------------------------------


def test_paginador_sem_coordenadas_diz_tribunal_e_etapa() -> None:
    """O slider sem ``containerId`` levanta na etapa ``paginação``."""
    detalhe = cpopg_html("trf5", "detail_paginated.html").replace("containerId", "outroId")

    with pytest.raises(PaginaInesperadaError) as exc_info:
        paginacao_da_tabela(detalhe, MOVIMENTACOES, "TRF5")

    assert (exc_info.value.tribunal, exc_info.value.etapa) == ("TRF5", "paginação")


def test_painel_sem_contagem_diz_o_tribunal() -> None:
    """O painel sem ``N resultados encontrados`` levanta com a sigla do tribunal."""
    detalhe = cpopg_html("trf5", "detail_normal.html").replace(">15 resultados encontrados<", "><")

    with pytest.raises(PaginaInesperadaError) as exc_info:
        paginacao_da_tabela(detalhe, MOVIMENTACOES, "TRF5")

    assert exc_info.value.tribunal == "TRF5"


def test_contagem_sem_o_paginador_diz_tribunal_e_etapa() -> None:
    """O detalhe com 24 movimentações (2 páginas) e sem o slider levanta na etapa ``contagem``.

    O detalhe paginado real do TRF5 perde o slider das movimentações; a contagem fica como veio.
    """
    detalhe = cpopg_html("trf5", "detail_paginated.html")
    assert detalhe.count("new Richfaces.Slider") == 1
    detalhe = detalhe.replace("new Richfaces.Slider", "new Richfaces.OutroWidget")

    with pytest.raises(PaginaInesperadaError) as exc_info:
        paginacao_da_tabela(detalhe, MOVIMENTACOES, "TRF5")

    assert (exc_info.value.tribunal, exc_info.value.etapa) == ("TRF5", "contagem")


def test_pagina_1_incompleta_diz_o_tribunal() -> None:
    """A página 1 de várias sem as 15 linhas levanta com a sigla do tribunal."""
    detalhe = cpopg_html("trf5", "detail_paginated.html")
    inicio = MOVIMENTACOES.tbody.search(detalhe)
    assert inicio is not None
    fim = detalhe.index("</tbody>", inicio.end())
    ultima = detalhe.rindex("<tr", inicio.end(), fim)

    with pytest.raises(PaginaInesperadaError) as exc_info:
        paginacao_da_tabela(detalhe[:ultima] + detalhe[fim:], MOVIMENTACOES, "TRF5")

    assert exc_info.value.tribunal == "TRF5"


def test_painel_sem_o_corpo_da_tabela_levanta() -> None:
    """O painel das movimentações com contagem e sem o ``<tbody>`` (markup novo) levanta, em vez de quebrar."""
    detalhe = cpopg_html("trf5", "detail_normal.html").replace(":processoEvento:tb", ":outraTabela:tb")

    with pytest.raises(PaginaInesperadaError):
        paginacao_da_tabela(detalhe, MOVIMENTACOES, "TRF5")


# --- páginas 2..N -------------------------------------------------------------


@responses.activate
def test_pagina_2_que_repete_a_pagina_1_levanta() -> None:
    """O paginador que devolve as linhas da página 1 como página 2 não duplica as movimentações.

    A página 2 real do TRF5 tem as linhas trocadas pelas 15 da página 1 do detalhe.
    """
    detalhe = cpopg_html("trf5", "detail_paginated.html")
    pagina_2 = cpopg_html("trf5", "movs_page_2.html", "utf-8")
    abre_1, abre_2 = MOVIMENTACOES.tbody.search(detalhe), MOVIMENTACOES.tbody.search(pagina_2)
    assert abre_1 is not None
    assert abre_2 is not None
    linhas_1 = detalhe[abre_1.end() : detalhe.index("</tbody>", abre_1.end())]
    pagina_2 = pagina_2[: abre_2.end()] + linhas_1 + pagina_2[pagina_2.index("</tbody>", abre_2.end()) :]
    responses.add(responses.POST, DETAIL_URL, body=pagina_2.encode())

    with pytest.raises(PaginaInesperadaError, match="repete os itens da página 1") as exc_info:
        com_paginas_extras(TRF5Scraper(sleep_time=0), detalhe, MOVIMENTACOES, "ca")

    assert _contexto(exc_info.value) == ("TRF5", "paginação", 2, None)


@responses.activate
def test_detalhe_sem_o_painel_da_tabela_sai_como_veio() -> None:
    """Sem o painel dos documentos, o detalhe volta igual e nenhuma página é pedida."""
    detalhe = cpopg_html("trf5", "detail_normal.html").replace(DOCUMENTOS.painel, "outroPainel")

    assert com_paginas_extras(TRF5Scraper(sleep_time=0), detalhe, DOCUMENTOS, "ca") is detalhe
    assert len(responses.calls) == 0


@responses.activate
def test_pausa_de_sleep_time_entre_as_paginas(mocker) -> None:
    """Cada página 2..N sai a ``sleep_time`` ou mais do pedido anterior da instância (``intervalo_entre_pedidos``)."""
    pausas = relogio_do_intervalo(mocker)
    responses.add(responses.POST, DETAIL_URL, body=load_sample_bytes("trf5", "cpopg/movs_page_2.html"))
    raspador = TRF5Scraper(sleep_time=0.25)
    raspador.intervalo_entre_pedidos.marcar_pedido()  # um pedido anterior da instância, que acabou de chegar

    com_paginas_extras(raspador, cpopg_html("trf5", "detail_paginated.html"), MOVIMENTACOES, "ca")

    assert pausas == [0.25]


@responses.activate
def test_pagina_2_conta_o_intervalo_desde_o_detalhe(mocker) -> None:
    """Sem pedido anterior no intervalo, a página 2 espera ``sleep_time`` desde o detalhe, e não sai colada nele."""
    pausas = relogio_do_intervalo(mocker)
    responses.add(responses.POST, DETAIL_URL, body=load_sample_bytes("trf5", "cpopg/movs_page_2.html"))
    raspador = TRF5Scraper(sleep_time=0.25)
    mocker.patch.object(raspador, "_ensure_field_ids", return_value={})
    mocker.patch.object(raspador, "_classe_payload_fields", return_value={})
    mocker.patch("juscraper.courts._trf.base.build_search_payload", return_value={})
    mocker.patch("juscraper.courts._trf.base.submit_search", return_value="busca")
    mocker.patch("juscraper.courts._trf.base.ca_da_busca", return_value="ca")
    detalhe = cpopg_html("trf5", "detail_paginated.html")
    mocker.patch("juscraper.courts._trf.base.fetch_detail", return_value=detalhe)

    raspador._fetch_one_na_sessao("0" * 20)  # noqa: SLF001 - o passo que pede o detalhe e as páginas extras

    assert pausas == [0.25]
