"""Unit tests for the TRF3 ``cjsg`` result count, page selection and list check.

The total comes from the ``N ~ TOTAL`` summary (``section.secao-total``); the
fallback is the ``i/TOTAL)`` counter of the first item. Synthetic cases start
from the real samples and remove only the summary or the counters.
"""
from __future__ import annotations

import re

import lxml.html
import pytest

from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.html import css_first, css_select, parse_html
from juscraper.courts.trf3 import cjsg_download
from juscraper.courts.trf3.cjsg_download import (
    _AVISO_VAZIO,
    PAGE_URL,
    _chaves,
    _check_lista,
    _total_de_paginas,
    build_cjsg_session,
    cjsg_download_manager,
    cjsg_n_results,
)
from juscraper.courts.trf3.cjsg_schemas import InputCJSGTRF3
from juscraper.utils import pagination
from juscraper.utils.pagination import selecao_de_paginas
from tests._helpers import load_sample, trocar_a_primeira, trocar_todas
from tests.trf3._cjsg_mock import TAMANHO_DOS_SAMPLES, pagina_com_documentos, pagina_distinta


def _sample(nome: str) -> str:
    return load_sample("trf3", f"cjsg/{nome}")


@pytest.mark.parametrize(
    ("nome", "total"),
    [
        ("results_normal_page_01.html", 591),
        ("results_normal_page_02.html", 591),
        ("single_page.html", 2),
        ("no_results.html", 0),
        ("turmas_recursais_page_01.html", 434),
        ("monocraticas_page_01.html", 845),
        ("monocraticas_turmas_recursais_page_01.html", 194),
        ("acordaos_2012.html", 68),
    ],
)
def test_cjsg_n_results_samples(nome, total):
    assert cjsg_n_results(_sample(nome)) == total


def _sem_resumo(html: str) -> str:
    inicio = html.index('<section class="secao-total">')
    while inicio != -1:
        fim = html.index("</section>", inicio) + len("</section>")
        html = html[:inicio] + html[fim:]
        inicio = html.find('<section class="secao-total">')
    assert "secao-total" not in html
    return html


def test_cjsg_n_results_fallback_pelo_contador_do_item():
    assert cjsg_n_results(_sem_resumo(_sample("results_normal_page_01.html"))) == 591


def test_cjsg_n_results_fallback_parseia_html_uma_vez(mocker):
    """Sem resumo, a cascata do contador usa a árvore já criada."""
    chamadas = []

    def contar_parse(html):
        chamadas.append(html)
        return parse_html(html)

    mocker.patch.object(cjsg_download, "parse_html", side_effect=contar_parse)
    mocker.patch.object(pagination.contagem, "parse_html", side_effect=contar_parse)

    assert cjsg_n_results(_sem_resumo(_sample("results_normal_page_01.html"))) == 591
    assert len(chamadas) == 1


def test_cjsg_n_results_fallback_com_o_marcador_no_item_nao_zera():
    """Sem resumo, o texto de um item que cita "Nenhum Resultado Encontrado" não zera o contador."""
    html = _sem_resumo(_sample("results_normal_page_01.html"))
    abertura = '<div class="informacoes-basicas">'
    html = trocar_a_primeira(html, abertura, f"{abertura}<span>Nenhum Resultado Encontrado na pesquisa de bens</span>")
    assert cjsg_n_results(html) == 591


def test_cjsg_n_results_sem_contagem_com_o_marcador_no_item_nao_zera():
    """Sem resumo nem contador, o item que cita "Nenhum Resultado Encontrado" não vira busca vazia."""
    html = trocar_todas(_sem_resumo(_sample("results_normal_page_01.html")), 'class="contagem"', 'class="ordem"')
    abertura = '<div class="informacoes-basicas">'
    html = trocar_a_primeira(html, abertura, f"{abertura}<span>Nenhum Resultado Encontrado na pesquisa de bens</span>")
    assert cjsg_n_results(html) is None


def test_cjsg_n_results_fallback_sem_resultados():
    assert cjsg_n_results(_sem_resumo(_sample("no_results.html"))) == 0


def test_cjsg_n_results_pagina_sem_lista_devolve_none():
    """The opening tab has no result list; dates in it must not pass for a total."""
    assert cjsg_n_results(_sample("index_acordaos.html")) is None


def test_total_de_paginas_le_o_total():
    assert _total_de_paginas(None, 3) == 3


def test_total_de_paginas_sem_resultados_baixa_so_a_primeira():
    assert _total_de_paginas(None, 0) == 1


def test_total_de_paginas_none_sem_total_levanta():
    with pytest.raises(ValueError, match="total de resultados"):
        _total_de_paginas(None, None)


def test_total_de_paginas_sem_total_nao_corta_o_pedido_explicito():
    assert _total_de_paginas(selecao_de_paginas([3, 1, 5, 2]), None) == 5


LISTAS = [
    "results_normal_page_01.html",
    "results_normal_page_02.html",
    "single_page.html",
    "acordaos_2012.html",
    "turmas_recursais_page_01.html",
    "monocraticas_page_01.html",
    "monocraticas_turmas_recursais_page_01.html",
    "no_results.html",
]


@pytest.mark.parametrize("nome", LISTAS)
def test_check_lista_aceita_todos_os_samples_de_lista(nome):
    """No false positive: every captured list page, zero hits included, passes."""
    _check_lista(_sample(nome), PAGE_URL)


AVISO_DE_ZERO = "Nenhum Resultado Encontrado"

# O aviso só dentro de <script>, fora de ``section.secao-paginas``: a página
# não é a lista de uma busca sem resultados.
AVISO_SO_EM_SCRIPT = (
    f'<html><head><script>var aviso = "{AVISO_DE_ZERO}";</script></head>'
    "<body><h1>Pesquisa de jurisprudência</h1></body></html>"
)


@pytest.mark.parametrize(
    "html",
    [
        pytest.param(_sample("index_acordaos.html"), id="formulario"),
        pytest.param("<html><body><h1>Sistema em manutencao</h1></body></html>", id="manutencao"),
        pytest.param("", id="corpo_vazio"),
        pytest.param(AVISO_SO_EM_SCRIPT, id="aviso_so_em_script"),
    ],
)
def test_check_lista_rejeita_pagina_que_nao_e_a_lista(html):
    """A 200 that is not the list raises, naming the URL it came from."""
    with pytest.raises(RuntimeError, match="não é a lista de resultados") as exc_info:
        _check_lista(html, PAGE_URL + "?np=3")

    assert PAGE_URL + "?np=3" in str(exc_info.value)


def test_check_lista_rejeita_aviso_fora_da_secao_de_paginas():
    """The notice only counts where the portal puts it, as in the count.

    Starts from the real zero-hits page and moves the notice out of
    ``section.secao-paginas`` into a paragraph: a page without documents that
    only quotes the phrase elsewhere is not the list.
    """
    original = _sample("no_results.html")
    doc = parse_html(original)
    assert _AVISO_VAZIO.presente(doc)
    for seletor in _AVISO_VAZIO.seletores:
        for secao in css_select(doc, seletor):
            secao.clear()
    assert not _AVISO_VAZIO.presente(doc)
    citacao = lxml.html.Element("p")
    citacao.text = f"Erro: {AVISO_DE_ZERO}"
    body = css_first(doc, "body")
    assert body is not None
    body.append(citacao)

    with pytest.raises(RuntimeError, match="não é a lista de resultados"):
        _check_lista(lxml.html.tostring(doc, encoding="unicode"), PAGE_URL)


@pytest.mark.parametrize("aviso", [AVISO_DE_ZERO.upper(), AVISO_DE_ZERO.lower()])
def test_check_lista_aceita_aviso_em_outra_caixa(aviso):
    """The zero-hits notice is matched regardless of letter case.

    Starts from the real zero-hits page and changes only the case of the notice.
    """
    original = _sample("no_results.html")
    html = trocar_todas(original, AVISO_DE_ZERO, aviso)
    assert AVISO_DE_ZERO not in html

    _check_lista(html, PAGE_URL)


def test_check_lista_devolve_os_documentos():
    """The list check returns the documents it found, none on the zero-hits page."""
    assert len(_check_lista(_sample("results_normal_page_01.html"), PAGE_URL)) == 10
    assert _check_lista(_sample("no_results.html"), PAGE_URL) == []


def test_manager_lista_sem_total_aceita_o_aviso_alem_do_fim():
    """With an unreadable total, an explicit page past the end may bring the notice.

    The real zero-hits page answers page 3: there is no total to say page 3 is
    within the search, so the notice is kept, as before.
    """
    lista = _lista_sem_total()
    sem_resultados = _sample("no_results.html")

    def request_fn(_method, url, params=None, **_kwargs):
        np = (params or {}).get("np")
        corpo = lista if np is None else sem_resultados if np == 3 else pagina_distinta(lista, np)
        return _Resposta(corpo, url)

    brutos = cjsg_download_manager(
        InputCJSGTRF3(pesquisa="medicamento", paginas=range(1, 4)),
        request_fn=request_fn,
        session=build_cjsg_session(),
        sleep_time=0,
    )

    assert brutos[-1] == sem_resultados


def test_manager_pagina_que_repete_outra_levanta():
    """Page 3 brings the documents of page 2: the portal ignored ``np``.

    Before, each page had its own check, and the repeated page entered the
    result as a new one.
    """
    pagina_2 = _sample("results_normal_page_02.html")

    def request_fn(_method, url, params=None, **_kwargs):
        return _Resposta(pagina_2 if params else _sample("results_normal_page_01.html"), url + f"?np={params}")

    with pytest.raises(ColetaParcialError) as exc_info:
        cjsg_download_manager(
            InputCJSGTRF3(pesquisa="medicamento", paginas=range(1, 4), tamanho_pagina=TAMANHO_DOS_SAMPLES),
            request_fn=request_fn,
            session=build_cjsg_session(),
            sleep_time=0,
        )

    causa = exc_info.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert "repete os itens da página 2" in str(causa)
    assert causa.pagina == 3


class _Resposta:
    """Minimal stand-in for ``requests.Response`` as the manager reads it."""

    def __init__(self, text: str, url: str):
        self.text = text
        self.url = url
        self.status_code = 200
        self.encoding = None


def _lista_sem_total() -> str:
    """A real list page with the summary and the item counters removed."""
    html = re.sub(
        r'<span class="contagem">.*?</span>',
        "",
        _sem_resumo(_sample("results_normal_page_01.html")),
        flags=re.DOTALL,
    )
    assert cjsg_n_results(html) is None
    return html


def _baixar(pagina: str, paginas, **filtros):
    """Run the manager with every response answered by ``pagina``.

    From page 2 on, the documents get the page number (:func:`pagina_distinta`):
    a page with the same documents as another raises.
    """
    chamadas: list[tuple[str, str]] = []

    def request_fn(method, url, params=None, **_kwargs):
        chamadas.append((method, url))
        np = (params or {}).get("np")
        return _Resposta(pagina if np is None else pagina_distinta(pagina, np), url)

    brutos = cjsg_download_manager(
        InputCJSGTRF3.model_validate(
            {"pesquisa": "medicamento", "paginas": paginas, "tamanho_pagina": TAMANHO_DOS_SAMPLES, **filtros}
        ),
        request_fn=request_fn,
        session=build_cjsg_session(),
        sleep_time=0,
    )
    return brutos, chamadas


def test_manager_lista_sem_total_legivel_mantem_o_pedido():
    """An unreadable total keeps the explicit request only for a recognized list.

    The page has documents, so it passes the list check; without a total there
    is nothing to cut the request by, and the three pages are downloaded.
    """
    pagina = _lista_sem_total()

    brutos, chamadas = _baixar(pagina, range(1, 4))

    assert brutos == [pagina, pagina_distinta(pagina, 2), pagina_distinta(pagina, 3)]
    assert len(chamadas) == 2 + 2


def test_manager_paginas_inteiro_baixa_da_primeira_ate_ela():
    """A model built outside the client pipeline may carry ``paginas`` as an int.

    The public contract reads it as pages 1 to n, so 2 downloads pages 1 and 2:
    the tab GET, the POST and one page GET.
    """
    pagina = _sample("results_normal_page_01.html")

    brutos, chamadas = _baixar(pagina, 2)

    assert brutos == [pagina, pagina_distinta(pagina, 2)]
    assert chamadas[-1] == ("GET", PAGE_URL)
    assert len(chamadas) == 2 + 1


def test_manager_lista_sem_total_legivel_e_paginas_none_levanta():
    """``paginas=None`` needs the total; a list without one says so."""
    with pytest.raises(ValueError, match="total de resultados"):
        _baixar(_lista_sem_total(), None)


def test_manager_sem_total_e_sem_lista_levanta_mesmo_com_paginas_explicitas():
    """The opening tab has no total either, but it is not a list: page 1 is not kept.

    Only page 1 is requested, so the error can only come from the check on the
    POST response, not from the check on the following pages.
    """
    with pytest.raises(RuntimeError, match="não é a lista de resultados"):
        _baixar(_sample("index_acordaos.html"), [1])


@pytest.mark.parametrize(("tamanho_pagina", "n_paginas"), [(10, 7), (30, 3), (50, 2)])
def test_manager_arredonda_paginas_para_cima(tamanho_pagina, n_paginas):
    """61 hits do not divide by 10, 30 or 50; the last partial page is downloaded.

    Requests: the tab GET, the POST (whose redirect is page 1) and one GET per
    page from 2 on.
    """
    base = trocar_todas(_sample("results_normal_page_01.html"), "591", "61")
    pagina_1 = pagina_com_documentos(base, tamanho_pagina)
    brutos, chamadas = _baixar(pagina_1, None, tamanho_pagina=tamanho_pagina)

    assert len(brutos) == n_paginas
    assert len(chamadas) == 2 + (n_paginas - 1)


def test_manager_documentos_sem_processo_nem_contador_nao_passam_por_repetidos():
    """Markup novo sem o processo e o contador: páginas diferentes não viram "repetidas".

    Sem chave nenhuma, a conferência de repetição não tem o que comparar, e
    as três páginas pedidas saem.
    """
    pagina = re.sub(
        r'<div class="processo">.*?</div>',
        "",
        _lista_sem_total(),
        flags=re.DOTALL,
    )
    assert _chaves(_check_lista(pagina, PAGE_URL)) == []

    brutos, _ = _baixar(pagina, range(1, 4))

    assert len(brutos) == 3
