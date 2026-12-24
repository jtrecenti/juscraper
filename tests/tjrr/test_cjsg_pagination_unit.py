"""Testes unitarios da extracao de contagem TJRR via util compartilhado (refs #87)."""
from __future__ import annotations

import contextlib
import re

import pytest

from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.html import HtmlElement, parse_html
from juscraper.courts.tjrr import download
from juscraper.courts.tjrr.download import (
    _achar_datatable_id,
    _datatables_with_pages,
    _download_page,
    _extract_cdata,
    _get_total_pages,
    _paginate,
    _pagination_form,
)
from juscraper.courts.tjrr.parse import _ACORDAOS, _MONOCRATICAS
from juscraper.courts.tjrr.schemas import InputCJSGTJRR
from tests._helpers import load_sample, trocar, trocar_todas
from tests.tjrr._helpers import get_datatable_id


def _sample(name: str) -> str:
    return load_sample("tjrr", f"cjsg/{name}")


def _soup(html: str) -> HtmlElement:
    return parse_html(html)


def test_get_total_pages_results_normal():
    html = _sample("step_02_search.html")
    assert _get_total_pages(html) == 1383


def test_get_total_pages_single_page_sample():
    html = _sample("single_page.html")
    assert _get_total_pages(html) == 65


def test_get_total_pages_no_results_sample():
    html = _sample("no_results.html")
    assert _get_total_pages(html) == 1


def test_get_total_pages_sem_o_paginador_levanta():
    r"""HTML derivado do sample real ``single_page.html``, sem o paginador.

    Sem ele, o total não vira 1 página (o download parava na primeira) nem
    2009, da ementa que diz "(fevereiro de 2009)" e casa ``de\s+(\d+)\)``
    no HTML bruto.
    """
    html = re.sub(r'<span class="ui-paginator-current">[^<]*</span>', "", _sample("single_page.html"))
    assert "ui-paginator-current" not in html
    assert "(fevereiro de 2009)" in html
    with pytest.raises(PaginaInesperadaError, match="TJRR: a tabela de resultados não traz o paginador") as erro:
        _get_total_pages(html)
    assert (erro.value.tribunal, erro.value.etapa) == ("TJRR", "contagem")
    with pytest.raises(ValueError, match="TJRR"):
        _datatables_with_pages(html, _soup(html))


def test_achar_datatable_id_from_results_sample():
    """The pagination id is read from the rendered page, never hardcoded."""
    dtid = _achar_datatable_id(_sample("step_02_search.html"), _ACORDAOS)
    assert dtid is not None
    assert dtid.startswith("formPesquisa:j_idt")
    assert dtid.endswith(":dataTablePesquisa")


def test_achar_datatable_id_follows_jsf_drift():
    """A different auto-generated id is picked up verbatim.

    This is the j_idt159 -> j_idt158 drift that broke pagination in prod; the id
    is read as is instead of falling back to a stale constant.
    """
    html = '<div id="formPesquisa:j_idt777:dataTablePesquisa" class="ui-datatable"></div>'
    assert _achar_datatable_id(html, _ACORDAOS) == "formPesquisa:j_idt777:dataTablePesquisa"


def test_achar_datatable_id_pins_base_table_not_second_or_tbody():
    """Must pin the base datatable id.

    Not ``dataTablePesquisa2`` (the second, distinct results table) nor the
    ``_data`` tbody.
    """
    html = (
        '<div id="formPesquisa:j_idt158:dataTablePesquisa2"></div>'
        '<tbody id="formPesquisa:j_idt158:dataTablePesquisa_data"></tbody>'
        '<div id="formPesquisa:j_idt158:dataTablePesquisa"></div>'
    )
    assert _achar_datatable_id(html, _ACORDAOS) == "formPesquisa:j_idt158:dataTablePesquisa"


def test_achar_datatable_id_falls_back_when_no_id_attribute():
    """Segundo nivel da cascata: o id aparece "solto" (ex.: em JS).

    Vem sem o atributo ``id="..."``. O primeiro seletor (ancorado em ``id="``) nao casa e
    a busca cai para o seletor sem ancora, em vez de levantar.
    """
    html = (
        '<script>PrimeFaces.cw("DataTable","w",'
        '{id:"formPesquisa:j_idt300:dataTablePesquisa"});</script>'
    )
    assert _achar_datatable_id(html, _ACORDAOS) == "formPesquisa:j_idt300:dataTablePesquisa"


def test_achar_datatable_id_falls_back_for_non_jidt_segment():
    r"""Terceiro nivel da cascata: o segmento do meio nao segue ``j_idt\d+``.

    Ex.: id nomeado ``resultTable``. Os dois primeiros seletores (presos a
    ``j_idt\d+``) nao casam e o seletor generico ``[\w-]+`` resolve.
    """
    html = '<div id="formPesquisa:resultTable:dataTablePesquisa"></div>'
    assert _achar_datatable_id(html, _ACORDAOS) == "formPesquisa:resultTable:dataTablePesquisa"


def test_achar_datatable_id_none_when_absent():
    assert _achar_datatable_id("<html><body>no datatable here</body></html>", _ACORDAOS) is None


class _FakeResp:
    def __init__(self, text: str):
        self.text = text
        self.encoding = "utf-8"


def test_paginate_payload_replicates_browser():
    """Camada 2 da issue #287: o POST AJAX de paginação replica o do navegador.

    Ele precisa ecoar o contexto completo do form de resultados (``consultaAtual``), disparar o
    evento de comportamento ``page`` do PrimeFaces, mandar as flags de
    feature do datatable e o offset ``_first`` absoluto — e enviar o header
    ``Faces-Request: partial/ajax``. O payload mínimo, sem essas peças, era
    silenciosamente ignorado pelo backend (devolvia sempre a página 1).
    Rede de segurança offline análoga aos testes de ``_achar_datatable_id``.
    """
    html = _sample("step_02_search.html")
    dtid = _achar_datatable_id(html, _ACORDAOS)
    assert dtid is not None
    captured: dict = {}

    def fake_request_fn(method, _url, **kwargs):
        captured["method"] = method
        captured["data"] = kwargs.get("data")
        captured["headers"] = kwargs.get("headers")
        return _FakeResp(
            f"<?xml version='1.0'?><partial-response><changes><update id=\"{dtid}\">"
            "<![CDATA[<tr></tr>]]></update></changes></partial-response>"
        )

    form = _pagination_form(_soup(html))
    _paginate(fake_request_fn, form, page=2, datatable_id=dtid)

    data = captured["data"]
    headers = captured["headers"]
    # Contexto completo do form ecoado — o termo de busca é o canário.
    assert data["formPesquisa:consultaAtual"] == "dano moral"
    # Evento "page" de comportamento do PrimeFaces.
    assert data["javax.faces.behavior.event"] == "page"
    assert data["javax.faces.partial.event"] == "page"
    # Offset absoluto da página 2 (rows=10 -> first=10).
    assert data[f"{dtid}_first"] == "10"
    # Flags de feature do datatable.
    assert data[f"{dtid}_skipChildren"] == "true"
    assert data[f"{dtid}_encodeFeature"] == "true"
    # ViewState da página 1, que o backend aceita em todas as páginas.
    assert data["javax.faces.ViewState"] == form["javax.faces.ViewState"]
    # Header AJAX que o backend JSF usa para tratar como partial-response.
    assert headers["Faces-Request"] == "partial/ajax"
    assert headers["X-Requested-With"] == "XMLHttpRequest"


@pytest.mark.parametrize(
    ("sample", "n_acordaos", "n_monocraticas"),
    [("step_02_search.html", 1383, 330), ("no_results.html", 1, 1)],
)
def test_datatables_with_pages_reads_each_paginator(sample, n_acordaos, n_monocraticas):
    """Cada tabela de resultados tem paginador próprio (#319)."""
    html = _sample(sample)
    assert _datatables_with_pages(html, _soup(html)) == [
        (_achar_datatable_id(html, _ACORDAOS), n_acordaos),
        (_achar_datatable_id(html, _MONOCRATICAS), n_monocraticas),
    ]


def test_datatables_with_pages_without_second_table():
    html = (
        '<div id="formPesquisa:j_idt1:dataTablePesquisa">'
        '<span class="ui-paginator-current">(1 of 7)</span></div>'
    )
    assert _datatables_with_pages(html, _soup(html)) == [("formPesquisa:j_idt1:dataTablePesquisa", 7)]


def test_datatables_with_pages_finds_second_table_in_other_container():
    """O id da tabela de monocráticas é procurado por conta própria.

    Se o número JSF dela divergir do da de acórdãos, ela não some em silêncio.
    """
    html = (
        '<div id="formPesquisa:j_idt1:dataTablePesquisa">'
        '<span class="ui-paginator-current">(1 of 7)</span></div>'
        '<div id="formPesquisa:j_idt9:dataTablePesquisa2">'
        '<span class="ui-paginator-current">(1 of 4)</span></div>'
    )
    assert _datatables_with_pages(html, _soup(html)) == [
        ("formPesquisa:j_idt1:dataTablePesquisa", 7),
        ("formPesquisa:j_idt9:dataTablePesquisa2", 4),
    ]


def test_datatables_with_pages_le_o_paginador_no_div_de_outro_id():
    """Sample real com as duas tabelas, 65 páginas de acórdãos e 41 de monocráticas.

    O ``div`` de acórdãos ganha outro id; a cascata acha o antigo no script do
    PrimeFaces. O paginador é lido no ``div`` que existe, e não no primeiro da
    página inteira, e a paginação usa o id dele.
    """
    html = _sample("single_page.html").replace(
        '<div id="formPesquisa:j_idt155:dataTablePesquisa" class="ui-datatable ui-widget">',
        '<div id="formPesquisa:tabela:dataTablePesquisa" class="ui-datatable ui-widget">',
    )
    assert _achar_datatable_id(html, _ACORDAOS) == "formPesquisa:j_idt155:dataTablePesquisa"
    assert _datatables_with_pages(html, _soup(html)) == [
        ("formPesquisa:tabela:dataTablePesquisa", 65),
        ("formPesquisa:j_idt155:dataTablePesquisa2", 41),
    ]


def test_datatables_with_pages_sem_o_div_de_acordaos_levanta():
    """Sem o ``div`` de acórdãos, o primeiro paginador da página é o de monocráticas.

    Sample real (acórdãos 65 páginas, monocráticas 41) sem o id do ``div`` de
    acórdãos e sem o paginador dele; o script do PrimeFaces ainda cita a
    tabela. Antes, a contagem lia a página inteira: "(1 of 41)" valia para os
    acórdãos, e as páginas 42 a 65 se perdiam sem erro.
    """
    div = '<div id="formPesquisa:j_idt155:dataTablePesquisa" class="ui-datatable ui-widget">'
    html = _sample("single_page.html")
    html = trocar(html, div, '<div class="ui-datatable ui-widget">')
    html = trocar_todas(html, '<span class="ui-paginator-current">(1 of 65)</span>', "")
    assert _get_total_pages(html) == 41
    with pytest.raises(PaginaInesperadaError, match="não traz o elemento dela"):
        _datatables_with_pages(html, _soup(html))


def test_datatables_with_pages_without_datatable():
    """Página sem tabela de resultados não levanta.

    A página 1 continua utilizável, como antes da #319.
    """
    html = "<html><body>nada</body></html>"
    assert _datatables_with_pages(html, _soup(html)) == []


def _pagina_falsa(datatable_id: str, page: int) -> str:
    """Uma linha de resultado da ``page``, como a resposta parcial de ``datatable_id``."""
    return (
        f'<div id="resultados{page}"><button id="formPesquisa:{datatable_id}:dataTablePesquisa:{page}:b">'
        "</button></div>"
    )


# A página 1 da busca, com um resultado: o formulário de resultados e uma linha.
_P1 = '<form id="formPesquisa"></form>' + _pagina_falsa("t", 0)


def _no_request(*_args, **_kwargs):
    """``request_fn`` que não deve ser chamado: ``_paginate`` está mockado."""
    raise AssertionError("request_fn não deveria ser chamado")


def _baixar(paginas):
    """``cjsg_download_manager`` da busca "x" com as ``paginas`` pedidas e ``request_fn`` que não pode ser chamado."""
    return download.cjsg_download_manager(InputCJSGTJRR(pesquisa="x", paginas=paginas), request_fn=_no_request)


@pytest.fixture
def paginate_calls(mocker) -> list:
    """Troca ``_paginate`` e ``time.sleep`` por dublês.

    Devolve as chamadas a ``_paginate`` como ``(page, datatable_id)``.
    """
    calls: list = []

    def fake(_request_fn, _form, page, datatable_id):
        calls.append((page, datatable_id))
        return _pagina_falsa(datatable_id, page), None

    mocker.patch.object(download, "_paginate", fake)
    mocker.patch("time.sleep")
    return calls


def _paginar_falso(chamadas: list):
    """``paginar`` de ``_download_page`` que anota ``(page, datatable_id)`` e devolve uma linha falsa."""

    def paginar(page, datatable_id):
        chamadas.append((page, datatable_id))
        return _pagina_falsa(datatable_id, page), None

    return paginar


def test_download_page_pages_both_tables_and_joins():
    chamadas: list = []
    out = _download_page(_paginar_falso(chamadas), 2, [("a", 5), ("a2", 3)], contextlib.nullcontext)
    assert chamadas == [(2, "a"), (2, "a2")]
    assert out == _pagina_falsa("a", 2) + _pagina_falsa("a2", 2)


def test_download_page_skips_table_past_its_end():
    chamadas: list = []
    _download_page(_paginar_falso(chamadas), 4, [("a", 5), ("a2", 3)], contextlib.nullcontext)
    assert chamadas == [(4, "a")]


def test_manager_pagina_alem_das_duas_tabelas_vai_para_o_log(mocker, paginate_calls, caplog):
    """Página explícita além do fim das duas tabelas: sai no log, sem requisição.

    Antes, a de acórdãos era pedida assim mesmo, e o backend decidia o que devolver.
    """
    mocker.patch.object(download, "_get_form_fields", return_value={})
    mocker.patch.object(download, "_search", return_value=_P1)
    mocker.patch.object(download, "_datatables_with_pages", return_value=[("a", 5), ("a2", 3)])
    mocker.patch.object(download, "_pagination_form", return_value={})
    with caplog.at_level("WARNING", logger="juscraper.tjrr"):
        out = _baixar([4, 9])
    assert out == [_pagina_falsa("a", 4)]
    assert paginate_calls == [(4, "a")]
    assert "TJRR: página 9 fora do intervalo 1-5" in caplog.text


@pytest.mark.parametrize(
    ("tables", "esperado", "chamadas"),
    [
        # Vai até o fim da tabela mais longa, mesmo quando é a de monocráticas.
        ([("a", 1), ("a2", 3)], [_P1, _pagina_falsa("a2", 2), _pagina_falsa("a2", 3)], [(2, "a2"), (3, "a2")]),
        # Paginador que lê 0 não apaga a página 1.
        ([("a", 0), ("a2", 0)], [_P1], []),
    ],
)
def test_manager_paginas_none(mocker, paginate_calls, tables, esperado, chamadas):
    mocker.patch.object(download, "_get_form_fields", return_value={})
    mocker.patch.object(download, "_search", return_value=_P1)
    mocker.patch.object(download, "_datatables_with_pages", return_value=tables)
    mocker.patch.object(download, "_pagination_form", return_value={})
    out = _baixar(None)
    assert out == esperado
    assert paginate_calls == chamadas


def test_manager_paginas_1_nao_conta_paginas(mocker, paginate_calls):
    """Com ``paginas=1``, nenhuma contagem nem paginação é feita."""
    mocker.patch.object(download, "_get_form_fields", return_value={})
    mocker.patch.object(download, "_search", return_value=_P1)
    contagem = mocker.patch.object(download, "_datatables_with_pages")
    form = mocker.patch.object(download, "_pagination_form")
    parse = mocker.spy(download, "parse_html")
    assert _baixar([1]) == [_P1]
    parse.assert_not_called()
    contagem.assert_not_called()
    form.assert_not_called()
    assert paginate_calls == []


def test_manager_le_o_form_da_pagina_1_uma_vez(mocker):
    """O HTML da página 1 é parseado uma vez, não a cada requisição de paginação.

    As quatro requisições (páginas 2 e 3 das duas tabelas)
    recebem o mesmo form.
    """
    html = _sample("step_02_search.html")
    mocker.patch.object(download, "_get_form_fields", return_value={})
    mocker.patch.object(download, "_search", return_value=html)
    mocker.patch("time.sleep")
    form = mocker.spy(download, "_pagination_form")
    recebidos: list = []

    def fake(_request_fn, form, page, datatable_id):
        recebidos.append(form)
        return _pagina_falsa(datatable_id, page), None

    mocker.patch.object(download, "_paginate", fake)
    _baixar(range(1, 4))
    assert form.call_count == 1
    assert len(recebidos) == 4
    assert all(r is form.spy_return for r in recebidos)
    assert recebidos[0]["formPesquisa:consultaAtual"] == "dano moral"


@pytest.mark.parametrize("paginas", [None, range(1, 4)])
def test_manager_parseia_o_html_da_pagina_1_uma_vez(mocker, paginas):
    """A contagem das tabelas e o form da paginação saem do mesmo parse.

    É um parse só do HTML inteiro da página 1, sem um ``BeautifulSoup`` para cada. A contagem
    (mockada aqui) ainda parseia o ``div`` de cada tabela no helper
    compartilhado ``extract_count_with_cascade``.
    """
    html = _sample("step_02_search.html")
    mocker.patch.object(download, "_get_form_fields", return_value={})
    mocker.patch.object(download, "_search", return_value=html)
    mocker.patch.object(download, "_get_total_pages", return_value=3)
    mocker.patch("time.sleep")
    mocker.patch.object(download, "_paginate", side_effect=lambda _r, _f, page, dtid: (_pagina_falsa(dtid, page), None))
    parse = mocker.spy(download, "parse_html")
    form = mocker.spy(download, "_pagination_form")
    out = _baixar(paginas)
    assert len(out) == 3
    assert parse.call_count == 1
    assert form.call_count == 1


@pytest.mark.parametrize("paginas", [None, [1, 2]])
def test_manager_sem_tabela_levanta_erro_da_tabela(mocker, paginas):
    """Página de resultados sem tabela (nem ViewState) levanta erro da tabela.

    O erro diz que falta a tabela de resultados, não o ViewState. Com ``paginas=None`` também: antes, a
    página 1 saía sozinha, como busca de uma página.
    """
    mocker.patch.object(download, "_get_form_fields", return_value={})
    mocker.patch.object(download, "_search", return_value='<form id="formPesquisa"></form>')
    with pytest.raises(PaginaInesperadaError, match="nenhuma tabela de resultados"):
        _baixar(paginas)


@pytest.mark.parametrize("paginas", [None, [1]])
def test_manager_resposta_que_nao_e_a_pagina_de_resultados_levanta(mocker, paginas):
    """A resposta da busca é o formulário (sample real), não a página de resultados.

    Também com só a página 1 pedida: antes, ela virava busca vazia.
    """
    mocker.patch.object(download, "_get_form_fields", return_value={})
    mocker.patch.object(download, "_search", return_value=_sample("step_01_consulta.html"))
    with pytest.raises(PaginaInesperadaError, match="não é a página de resultados") as exc_info:
        _baixar(paginas)
    assert exc_info.value.pagina == 1


def _manager_com_paginas(mocker, paginate) -> None:
    """Página 1 com um resultado, 3 páginas na tabela ``t`` e ``paginate`` no lugar do HTML de ``_paginate``."""
    mocker.patch.object(download, "_get_form_fields", return_value={})
    mocker.patch.object(download, "_search", return_value=_P1)
    mocker.patch.object(download, "_datatables_with_pages", return_value=[("t", 3)])
    mocker.patch.object(download, "_pagination_form", return_value={})
    mocker.patch.object(download, "_paginate", side_effect=lambda *args: (paginate(*args), None))
    mocker.patch("time.sleep")


def test_manager_pagina_que_repete_a_1_levanta(mocker):
    """O backend que ignora o ``_first`` devolve as linhas da página 1 (#287, camada 2).

    A página 2 traz o mesmo conjunto de linhas da 1: levanta, em vez de
    entrar no resultado como página nova.
    """
    _manager_com_paginas(mocker, lambda _r, _f, _page, dtid: _pagina_falsa(dtid, 0))
    with pytest.raises(ColetaParcialError) as exc_info:
        _baixar([1, 2])
    assert "repete os itens da página 1" in str(exc_info.value.__cause__)


def test_manager_pagina_dentro_do_total_sem_linhas_levanta(mocker):
    """A resposta parcial da página 2 traz a tabela sem linhas, dentro do total."""
    _manager_com_paginas(mocker, lambda *_args: "")
    with pytest.raises(ColetaParcialError) as exc_info:
        _baixar(None)
    assert "deveria trazer resultados" in str(exc_info.value.__cause__)


def test_extract_cdata_le_o_update_da_tabela_pedida():
    """Sample real da página 2 de acórdãos: as 10 linhas, sem o ``update`` do ViewState."""
    html = _extract_cdata(_sample("step_03_pagina_02.xml"), get_datatable_id())
    assert len(re.findall(r'<div id="resultados\d+"', html)) == 10
    assert "javax.faces.ViewState" not in html


@pytest.mark.parametrize(
    ("sample", "tabela"),
    [
        # A resposta parcial é da outra tabela.
        ("step_04_pagina_02_monocraticas.xml", "dataTablePesquisa"),
        # O formulário de busca no lugar da resposta parcial (sessão expirada).
        ("step_01_consulta.html", "dataTablePesquisa"),
    ],
)
def test_extract_cdata_sem_o_update_da_tabela_levanta(sample, tabela):
    """Antes, valia o maior bloco CDATA, ou a página inteira quando não era XML."""
    with pytest.raises(PaginaInesperadaError, match="não é a resposta parcial JSF com a tabela pedida") as exc_info:
        _extract_cdata(_sample(sample), get_datatable_id(tabela), 2)
    assert exc_info.value.pagina == 2


def test_pagination_form_sem_viewstate_levanta():
    with pytest.raises(RuntimeError, match="ViewState"):
        _pagination_form(_soup("<html><body>sem form</body></html>"))


def test_manager_pagina_2_sozinha_que_repete_a_1_levanta(mocker):
    """Com ``paginas=[2]``, a página 1 da busca não é pedida, mas as linhas dela contam na conferência."""
    _manager_com_paginas(mocker, lambda _r, _f, _page, dtid: _pagina_falsa(dtid, 0))
    with pytest.raises(PaginaInesperadaError, match="página 2 da busca repete os itens da página 1"):
        _baixar([2])
