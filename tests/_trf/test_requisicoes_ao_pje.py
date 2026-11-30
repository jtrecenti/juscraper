"""O que cada requisição da família ``_trf`` envia ao PJe ConsultaPública.

Formulário, busca, detalhe, página 2 das movimentações e peça: método, URL,
corpo e query de cada uma, montados a partir dos ids JSF extraídos das
respostas reais do TRF5 e do TJPE. Os corpos esperados são literais,
sem passar pelos builders do raspador. Também a detecção do bloqueio do
Akamai (403 ``Access Denied``), que vale para toda requisição.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

import pytest
import responses
from requests import PreparedRequest

from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.courts._trf.base import TRFConsultaScraper
from juscraper.courts._trf.download import (
    DETAIL_PATH,
    DOC_HTML_PATH,
    LISTVIEW_PATH,
    MOVIMENTACOES,
    com_paginas_extras,
    extract_documento_urls,
    fetch_detail,
    fetch_documento,
    fetch_form,
    fetch_movs_page,
    paginacao_da_tabela,
    submit_search,
)
from juscraper.courts._trf.parse import parse_detail
from juscraper.courts.tjpe.consulta_publica import TJPEConsultaPublicaScraper
from juscraper.courts.trf5.client import TRF5Scraper
from tests._helpers import corpo_form_enviado, load_sample, load_sample_bytes, params_enviados, url_enviada

FORM_URLENCODED_UTF8 = "application/x-www-form-urlencoded; charset=utf-8"


def _detalhe(tribunal: str, nome: str) -> str:
    return load_sample_bytes(tribunal, f"cpopg/{nome}").decode("latin-1")


def _content_type(request: PreparedRequest) -> str:
    return str(request.headers.get("Content-Type", "")).lower()


# --- busca --------------------------------------------------------------------


class Busca(NamedTuple):
    """Um CNJ achado e os ids JSF do ``form_initial.html`` do tribunal."""

    raspador: type[TRFConsultaScraper]
    sigla: str
    cnj: str
    # ``processoReferenciaInput``, ``nomeAdv``, ``classeJudicial``, ``Decoration`` e o gatilho da pesquisa.
    ids: tuple[str, str, str, str, str]
    ca: str


BUSCAS = [
    pytest.param(
        Busca(
            TRF5Scraper,
            "trf5",
            "0058457-31.2025.4.05.8000",
            ("j_id162", "j_id180", "j_id189", "j_id223", "fPP:j_id244"),
            "3914cbcacda1e9c79957a8485c319c961178ebde1719a18b",
        ),
        id="trf5",
    ),
    pytest.param(
        Busca(
            TJPEConsultaPublicaScraper,
            "tjpe",
            "0014700-69.2021.8.17.2370",
            ("j_id163", "j_id181", "j_id190", "j_id224", "fPP:j_id245"),
            "bf5c97954c57c3c3b9e6d9b9fc0f4ef0576973d00683cc1b",
        ),
        id="tjpe",
    ),
]


def _corpo_da_busca(busca: Busca) -> dict[str, str]:
    """O formulário da busca com só o número do processo preenchido, como o JS do PJe o envia."""
    referencia, advogado, classe, oab, gatilho = busca.ids
    return {
        "AJAXREQUEST": "_viewRoot",
        "fPP:numProcesso-inputNumeroProcessoDecoration:numProcesso-inputNumeroProcesso": busca.cnj,
        "mascaraProcessoReferenciaRadio": "on",
        f"fPP:{referencia}:processoReferenciaInput": "",
        "fPP:dnp:nomeParte": "",
        f"fPP:{advogado}:nomeAdv": "",
        f"fPP:{classe}:classeJudicial": "",
        f"fPP:{classe}:sgbClasseJudicial_selection": "",
        "fPP:dataAutuacaoDecoration:dataAutuacaoInicioInputDate": "",
        "fPP:dataAutuacaoDecoration:dataAutuacaoFimInputDate": "",
        "tipoMascaraDocumento": "on",
        "fPP:dpDec:documentoParte": "",
        "fPP:Decoration:numeroOAB": "",
        f"fPP:Decoration:{oab}": "",
        "fPP:Decoration:estadoComboOAB": "org.jboss.seam.ui.NoSelectionConverter.noSelectionValue",
        "fPP": "fPP",
        "autoScroll": "",
        "javax.faces.ViewState": "j_id1",
        gatilho: gatilho,
        "AJAX:EVENTS_COUNT": "1",
    }


@pytest.mark.parametrize("busca", BUSCAS)
@responses.activate
def test_consulta_envia_formulario_busca_e_detalhe_com_os_ids_do_formulario_real(busca: Busca) -> None:
    """``GET`` do formulário, ``POST`` da busca com o formulário inteiro e ``GET`` do detalhe com o ``ca`` achado."""
    scraper = busca.raspador(sleep_time=0)
    list_url = scraper.BASE_URL + LISTVIEW_PATH
    detail_url = scraper.BASE_URL + DETAIL_PATH
    responses.add(responses.GET, list_url, body=load_sample_bytes(busca.sigla, "cpopg/form_initial.html"))
    responses.add(responses.POST, list_url, body=load_sample(busca.sigla, "cpopg/search_one_result.html"))
    responses.add(responses.GET, detail_url, body=load_sample_bytes(busca.sigla, "cpopg/detail_normal.html"))

    (html,) = scraper.cpopg_download(busca.cnj.replace("-", "").replace(".", ""))

    formulario, pesquisa, detalhe = (chamada.request for chamada in responses.calls)
    assert (formulario.method, url_enviada(formulario)) == ("GET", list_url)
    assert (pesquisa.method, url_enviada(pesquisa)) == ("POST", list_url)
    assert corpo_form_enviado(pesquisa) == _corpo_da_busca(busca)
    assert _content_type(pesquisa) == FORM_URLENCODED_UTF8
    assert (detalhe.method, url_enviada(detalhe).split("?")[0]) == ("GET", detail_url)
    assert params_enviados(detalhe) == {"ca": busca.ca}
    assert html is not None
    assert parse_detail(html)["processo"] == busca.cnj


# --- página 2 das movimentações -----------------------------------------------


class Slider(NamedTuple):
    """O slider das movimentações do ``detail_paginated.html``, lido à mão."""

    formulario: str
    campo: str  # o input que leva o número da página
    ouvinte: str  # o ``similarityGroupingId`` do Ajax
    container: str  # o painel que o Ajax atualiza


@pytest.mark.parametrize(
    ("raspador", "sigla", "slider", "n_movs"),
    [
        pytest.param(
            TRF5Scraper,
            "trf5",
            Slider("j_id146:j_id561", "j_id146:j_id561:j_id562", "j_id146:j_id561:j_id563", "j_id146:j_id474"),
            24,
            id="trf5",
        ),
        pytest.param(
            TJPEConsultaPublicaScraper,
            "tjpe",
            Slider("j_id147:j_id562", "j_id147:j_id562:j_id563", "j_id147:j_id562:j_id564", "j_id147:j_id475"),
            16,
            id="tjpe",
        ),
    ],
)
@responses.activate
def test_pagina_2_das_movimentacoes_reproduz_o_post_do_slider_do_detalhe(
    raspador: type[TRFConsultaScraper], sigla: str, slider: Slider, n_movs: int
) -> None:
    """O ``POST`` da página 2 leva o painel em ``AJAXREQUEST`` e o slider do detalhe com ``2``.

    As linhas da página 2 entram no detalhe: o processo sai com todas as movimentações.
    """
    scraper = raspador(sleep_time=0)
    detail_url = scraper.BASE_URL + DETAIL_PATH
    responses.add(responses.POST, detail_url, body=load_sample_bytes(sigla, "cpopg/movs_page_2.html"))

    mesclado = com_paginas_extras(scraper, _detalhe(sigla, "detail_paginated.html"), MOVIMENTACOES, "ca-do-detalhe")

    (pagina_2,) = (chamada.request for chamada in responses.calls)
    assert (pagina_2.method, url_enviada(pagina_2)) == ("POST", detail_url)
    assert corpo_form_enviado(pagina_2) == {
        "AJAXREQUEST": slider.container,
        slider.campo: "2",
        slider.formulario: slider.formulario,
        "autoScroll": "",
        "javax.faces.ViewState": "j_id3",
        slider.ouvinte: slider.ouvinte,
        "AJAX:EVENTS_COUNT": "1",
    }
    assert _content_type(pagina_2) == FORM_URLENCODED_UTF8
    assert len(parse_detail(mesclado)["movimentacoes"]) == n_movs


# --- peça ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raspador", "sigla"),
    [(TRF5Scraper, "trf5"), (TJPEConsultaPublicaScraper, "tjpe")],
    ids=["trf5", "tjpe"],
)
@responses.activate
def test_peca_e_pedida_com_o_ca_e_o_id_do_link_do_detalhe(raspador: type[TRFConsultaScraper], sigla: str) -> None:
    """O ``GET`` da peça leva o ``ca`` e o ``idProcessoDoc`` do link do detalhe e o ``codigo`` vazio do PJe."""
    scraper = raspador(sleep_time=0)
    doc_url = scraper.BASE_URL + DOC_HTML_PATH
    ca, id_peca = extract_documento_urls(_detalhe(sigla, "detail_normal.html"))[0]
    responses.add(responses.GET, doc_url, body=b"<html><body>Despacho</body></html>")

    conteudo = fetch_documento(scraper, scraper.BASE_URL, ca, id_peca)

    (peca,) = (chamada.request for chamada in responses.calls)
    assert (peca.method, url_enviada(peca).split("?")[0]) == ("GET", doc_url)
    assert params_enviados(peca) == {"ca": ca, "idProcessoDoc": id_peca, "codigo": ""}
    assert conteudo == b"<html><body>Despacho</body></html>"


# --- bloqueio do Akamai -------------------------------------------------------

AKAMAI_403 = (
    b"<HTML><HEAD><TITLE>Access Denied</TITLE></HEAD><BODY><H1>Access Denied</H1>"
    b" Reference&#32;&#35;18&#46;27f62917&#46;1779623119&#46;a59b1f4c</BODY></HTML>"
)


def _pagina_2(scraper: TRFConsultaScraper) -> object:
    paginacao = paginacao_da_tabela(_detalhe("trf5", "detail_paginated.html"), MOVIMENTACOES, "TRF5")
    assert paginacao is not None
    assert paginacao.paginador is not None
    return fetch_movs_page(scraper, scraper.BASE_URL, paginacao.paginador, 2, "ca")


REQUISICOES: list[tuple[str, str, Callable[[TRFConsultaScraper], object]]] = [
    ("GET", LISTVIEW_PATH, lambda s: fetch_form(s, s.BASE_URL)),
    ("POST", LISTVIEW_PATH, lambda s: submit_search(s, s.BASE_URL, {"AJAXREQUEST": "_viewRoot"})),
    ("GET", DETAIL_PATH, lambda s: fetch_detail(s, s.BASE_URL, "ca")),
    ("POST", DETAIL_PATH, _pagina_2),
    ("GET", DOC_HTML_PATH, lambda s: fetch_documento(s, s.BASE_URL, "ca", "1")),
]


@pytest.mark.parametrize(
    ("metodo", "caminho", "pedir"), REQUISICOES, ids=["formulario", "busca", "detalhe", "pagina_2", "peca"]
)
@responses.activate
def test_bloqueio_do_akamai_levanta_sem_retentar_em_cada_requisicao(
    metodo: str, caminho: str, pedir: Callable[[TRFConsultaScraper], object]
) -> None:
    """O 403 ``Access Denied`` do Akamai vira ``BotChallengeBlockedError`` do tribunal, na primeira resposta.

    O perfil permite 3 tentativas; o bloqueio vale para a sessão inteira, e
    retentar só alongaria a espera.
    """
    scraper = TRF5Scraper(sleep_time=0, politica={"cpopg": {"max_retries": 3, "base_backoff": 0.001}})
    responses.add(metodo, scraper.BASE_URL + caminho, body=AKAMAI_403, status=403)

    with pytest.raises(BotChallengeBlockedError) as exc_info:
        pedir(scraper)

    assert exc_info.value.tribunal == "TRF5"
    assert exc_info.value.reference == "18.27f62917.1779623119.a59b1f4c"
    assert len(responses.calls) == 1
