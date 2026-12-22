"""Linhas inteiras do parser e pedidos inteiros do download do cjsg do TJRR, contra os samples reais.

O teste de mutação (``scripts/mutacao.py tj-norte-centro-oeste``) mostrou o que os
contratos não conferiam: o corpo da busca e o da paginação só por amostra de
campos (o ViewState, o botão de envio e os campos ocultos podiam sumir), o AJAX
do relator só por cinco campos, o perfil HTTP de cada pedido, o intervalo entre
os pedidos de tabela e a gravação na pasta da retomada. Aqui cada pedido é
comparado inteiro com os valores do sample, e cada linha do DataFrame também.
"""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import parse_qs

import pandas as pd
import pytest
import responses
from requests.structures import CaseInsensitiveDict
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.html import parse_html
from juscraper.courts.tjrr.download import _classes, _datatables_with_pages, _extract_cdata, _get_total_pages
from juscraper.courts.tjrr.parse import cjsg_parse_manager
from tests._helpers import corpo_enviado, load_sample, timeout_enviado, trocar, trocar_todas
from tests.tjrr._helpers import INDEX_URL

_RELATOR_ALMIRO = "br.jus.tjrr.bpu.domain.model.MagistradoBPU(matricula:3010559, nomeRegimental:ALMIRO PADILHA)"


def _viewstate_do_sample(sample: str) -> str:
    """O ViewState do campo oculto do sample, como o navegador o manda de volta."""
    [valor] = re.findall(
        r'name="javax\.faces\.ViewState" id="j_id1:javax\.faces\.ViewState:0" value="([^"]+)"',
        load_sample("tjrr", f"cjsg/{sample}"),
    )
    return str(valor)


_VIEWSTATE_DO_FORMULARIO = _viewstate_do_sample("step_01_consulta.html")
_VIEWSTATE_DA_PAGINA_1 = _viewstate_do_sample("step_02_search.html")
[_VIEWSTATE_DO_AJAX] = re.findall(r'ViewState:0"><!\[CDATA\[(.*?)\]\]>', load_sample("tjrr", "cjsg/relator_ajax.xml"))

# Linhas de step_02_search.html (busca "dano moral"): 10 acórdãos e 10 monocráticas.
_LINHAS_STEP_02 = [
    ("0849508-59.2025.8.23.0010", "AC - Apelação Cível", "Parte Ficticia 12", "Câmara Cível", 13, 13, "acordao"),
    ("0805782-98.2026.8.23.0010", "AC - Apelação Cível", "Parte Ficticia 12", "Câmara Cível", 13, 13, "acordao"),
    ("0828840-04.2024.8.23.0010", "AC - Apelação Cível", "ELAINE BIANCHI", "Câmara Cível", 13, 13, "acordao"),
    ("0809167-54.2026.8.23.0010", "AC - Apelação Cível", "TÂNIA VASCONCELOS", "Câmara Cível", 13, 13, "acordao"),
    ("0802487-73.2025.8.23.0047", "AC - Apelação Cível", "Parte Ficticia 12", "Câmara Cível", 13, 13, "acordao"),
    ("0800221-11.2026.8.23.0005", "AC - Apelação Cível", "ELAINE BIANCHI", "Câmara Cível", 13, 13, "acordao"),
    ("0800580-92.2025.8.23.0005", "AC - Apelação Cível", "MOZARILDO CAVALCANTI", "Câmara Cível", 13, 13, "acordao"),
    ("0808963-10.2026.8.23.0010", "AC - Apelação Cível", "TÂNIA VASCONCELOS", "Câmara Cível", 13, 13, "acordao"),
    (
        "0800128-37.2025.8.23.0020", "AgIntAC - Agravo Interno na Apelação Cível", "ELAINE BIANCHI", "Câmara Cível",
        13, 13, "acordao",
    ),
    ("0835433-15.2025.8.23.0010", "AC - Apelação Cível", "TÂNIA VASCONCELOS", "Câmara Cível", 13, 13, "acordao"),
    ("0817382-53.2025.8.23.0010", "AC - Apelação Cível", "CRISTÓVÃO SUTER", "Câmara Cível", 13, 13, "monocratica"),
    (
        "0805462-53.2023.8.23.0010", "ACr - Apelação Criminal", "TÂNIA VASCONCELOS", "Vice-Presidência",
        13, 13, "monocratica",
    ),
    ("0815512-41.2023.8.23.0010", "AC - Apelação Cível", "CRISTÓVÃO SUTER", "Câmara Cível", 12, 12, "monocratica"),
    ("0844294-87.2025.8.23.0010", "AC - Apelação Cível", "CRISTÓVÃO SUTER", "Câmara Cível", 12, 12, "monocratica"),
    ("0801894-58.2025.8.23.0010", "AC - Apelação Cível", "CRISTÓVÃO SUTER", "Câmara Cível", 11, 11, "monocratica"),
    ("0837494-43.2025.8.23.0010", "AC - Apelação Cível", "CRISTÓVÃO SUTER", "Câmara Cível", 11, 11, "monocratica"),
    ("0849393-38.2025.8.23.0010", "AC - Apelação Cível", "CRISTÓVÃO SUTER", "Câmara Cível", 10, 10, "monocratica"),
    ("0845030-08.2025.8.23.0010", "AC - Apelação Cível", "CRISTÓVÃO SUTER", "Câmara Cível", 10, 10, "monocratica"),
    ("0831708-81.2026.8.23.0010", "AC - Apelação Cível", "CRISTÓVÃO SUTER", "Câmara Cível", 10, 10, "monocratica"),
    ("0813246-47.2024.8.23.0010", "AC - Apelação Cível", "Parte Ficticia 12", "Câmara Cível", 10, 10, "monocratica"),
]

_COLUNAS = [
    "processo", "classe", "relator", "orgao_julgador", "data_julgamento", "data_publicacao", "ementa", "tipo_decisao",
]


def _sem_nulos(linha: pd.Series) -> dict:
    return linha.where(linha.notna(), None).to_dict()


def test_linhas_inteiras_da_pagina_1():
    """As 20 linhas de step_02_search.html, campo a campo (as datas são de novembro de 2026)."""
    df = cjsg_parse_manager([load_sample("tjrr", "cjsg/step_02_search.html")])

    assert list(df.columns) == _COLUNAS
    linhas = [
        (r.processo, r.classe, r.relator, r.orgao_julgador, r.data_julgamento, r.data_publicacao, r.tipo_decisao)
        for r in df.itertuples()
    ]
    assert linhas == [
        (p, c, rel, o, date(2026, 11, dj), date(2026, 11, dp), t) for p, c, rel, o, dj, dp, t in _LINHAS_STEP_02
    ]
    # Só os acórdãos trazem ementa.
    assert df["ementa"].notna().tolist() == [True] * 10 + [False] * 10


def test_linha_inteira_com_ementa_e_segredo_de_justica():
    """Documento 10 de step_02_search.html: a classe vem antes da linha "Segredo de justiça", que não a substitui."""
    df = cjsg_parse_manager([load_sample("tjrr", "cjsg/step_02_search.html")])

    assert _sem_nulos(df.iloc[9]) == {
        "processo": "0835433-15.2025.8.23.0010",
        "classe": "AC - Apelação Cível",
        "relator": "TÂNIA VASCONCELOS",
        "orgao_julgador": "Câmara Cível",
        "data_julgamento": date(2026, 11, 13),
        "data_publicacao": date(2026, 11, 13),
        "ementa": (
            "DIREITO DE FAMÍLIA. APELAÇÃO CÍVEL. AÇÃO DECLARATÓRIA DE ALIENACÃO PARENTAL. PEDIDO CONTRAPOSTO. "
            "MEDIDAS ESTRUTURANTES DE PROTEÇÃO À MENOR. NULIDADE CITRA PETITA RECONHECIDA. RECURSO CONHECIDO EM "
            "PARTE E PARCIALMENTE PROVIDO."
        ),
        "tipo_decisao": "acordao",
    }


def test_ementa_sai_sem_espaco_nao_separavel():
    r"""A ementa do documento 1 de step_02_search.html vem com espaço não separável (``\xa0``), que sai como espaço."""
    df = cjsg_parse_manager([load_sample("tjrr", "cjsg/step_02_search.html")])
    ementa = str(df.loc[0, "ementa"])

    assert ementa.startswith("DIREITO DO CONSUMIDOR E DIREITO BANCÁRIO. APELAÇÃO CÍVEL. EMPRÉSTIMO CONSIGNADO.")
    assert "\xa0" not in ementa
    assert ementa.endswith("Rel. Des. Erick Linhares, Câmara Cível, j. 14.06.2024.")


def test_data_de_publicacao_diferente_da_de_julgamento():
    """Documento 5 de single_page.html: julgado em 30/10 e publicado em 03/11/2026."""
    df = cjsg_parse_manager([load_sample("tjrr", "cjsg/single_page.html")])

    linha = _sem_nulos(df.iloc[4].drop("ementa"))
    assert linha == {
        "processo": "0849049-57.2025.8.23.0010",
        "classe": "AC - Apelação Cível",
        "relator": "ELAINE BIANCHI",
        "orgao_julgador": "Câmara Cível",
        "data_julgamento": date(2026, 10, 30),
        "data_publicacao": date(2026, 11, 3),
        "tipo_decisao": "acordao",
    }


def test_classes_do_formulario_sem_a_opcao_em_branco():
    """As 256 "Espécies de Recurso" de step_01_consulta.html; a opção ``0``, em branco, fica de fora.

    A opção ``5`` vem com espaço no fim ("...de Greve "), que sai do nome.
    """
    opcoes = _classes(parse_html(load_sample("tjrr", "cjsg/step_01_consulta.html"))).opcoes

    assert len(opcoes) == 256
    assert [(o.nome, o.valor) for o in opcoes[:6]] == [
        ("Ação Cautelar", "1"),
        ("Ação Cível", "2"),
        ("Ação Civil Pública", "3"),
        ("Ação Declaratória de Greve", "4"),
        ("Ação Declaratória de Ilegalidade de Greve", "5"),
        ("Ação Declaratória de Nulidade Insanável", "6"),
    ]
    assert (opcoes[-1].nome, opcoes[-1].valor) == ("Tutela Antecipada", "256")


def test_pagina_so_com_a_tabela_de_monocraticas():
    """single_page.html sem a tabela de acórdãos: a de monocráticas ainda é lida, com as 41 páginas dela."""
    html = re.sub(r":dataTablePesquisa(?!\w)", ":outraCoisa", load_sample("tjrr", "cjsg/single_page.html"))

    assert _datatables_with_pages(html, parse_html(html)) == [("formPesquisa:j_idt155:dataTablePesquisa2", 41)]


# --- Pedidos -----------------------------------------------------------------

# O corpo da busca de "dano moral" sem filtro: os campos de ``menuinicial`` em
# step_01_consulta.html (checkbox desmarcado fica de fora, como no navegador) e
# o botão de envio.
_BUSCA = {
    "menuinicial": ["menuinicial"],
    "menuinicial:j_idt28": ["dano moral"],
    "menuinicial:j_idt30": [""],
    "menuinicial:numProcesso": [""],
    "menuinicial:j_idt42_collapsed": ["true"],
    "menuinicial:datainicial_input": [""],
    "menuinicial:datafinal_input": [""],
    "menuinicial:tipoProcedimento": [""],
    "menuinicial:j_idt60_collapsed": ["true"],
    "menuinicial:j_idt67": [""],
    "menuinicial:tipoClasseList": ["0"],
    "javax.faces.ViewState": [_VIEWSTATE_DO_FORMULARIO],
}

# O ``formPesquisa`` de step_02_search.html, que a paginação ecoa.
_DTID = "formPesquisa:j_idt155:dataTablePesquisa"
_DTID2 = "formPesquisa:j_idt155:dataTablePesquisa2"
_FORM_PESQUISA = {
    "formPesquisa": ["formPesquisa"],
    "formPesquisa:consultaAtual": ["dano moral"],
    "formPesquisa:numProcesso": [""],
    "formPesquisa:j_idt122_collapsed": ["true"],
    "formPesquisa:datainicial_input": [""],
    "formPesquisa:datafinal_input": [""],
    "formPesquisa:tipoProcedimento": [""],
    "formPesquisa:j_idt140_collapsed": ["true"],
    "formPesquisa:j_idt147": [""],
    "formPesquisa:tipoClasseList": ["0"],
    "formPesquisa:j_idt155_activeIndex": ["0"],
    # O seletor de linhas por página aparece em cima e embaixo de cada tabela.
    f"{_DTID}_rppDD": ["10", "10"],
    f"{_DTID2}_rppDD": ["10", "10"],
    **{f"{_DTID}:{i}:j_idt206_active": [""] for i in range(9)},
    **{f"{_DTID2}:{i}:j_idt260_active": [""] for i in (0, 2, 3, 4, 5, 6, 7, 8, 9)},
    "javax.faces.ViewState": [_VIEWSTATE_DA_PAGINA_1],
}


def _paginacao(dtid: str, first: str) -> dict:
    return {
        **_FORM_PESQUISA,
        "javax.faces.partial.ajax": ["true"],
        "javax.faces.source": [dtid],
        "javax.faces.partial.execute": [dtid],
        "javax.faces.partial.render": [dtid],
        "javax.faces.behavior.event": ["page"],
        "javax.faces.partial.event": ["page"],
        f"{dtid}_pagination": ["true"],
        f"{dtid}_first": [first],
        f"{dtid}_rows": ["10"],
        f"{dtid}_skipChildren": ["true"],
        f"{dtid}_encodeFeature": ["true"],
    }


_HEADERS_DA_BUSCA = {
    "Origin": "https://jurisprudencia.tjrr.jus.br",
    "Referer": "https://jurisprudencia.tjrr.jus.br/",
    "Content-Type": "application/x-www-form-urlencoded",
}
_HEADERS_AJAX = {
    "Origin": "https://jurisprudencia.tjrr.jus.br",
    "Referer": "https://jurisprudencia.tjrr.jus.br/",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Faces-Request": "partial/ajax",
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/xml, text/xml, */*; q=0.01",
}
# Prazos distintos por perfil, para ver o perfil de cada pedido no ``timeout`` enviado.
_POLITICA = {"formulario": {"timeout": 11}, "cjsg": {"timeout": 22}}


def _registrar(corpo: str, content_type: str = "text/html; charset=UTF-8") -> None:
    responses.add(responses.POST, INDEX_URL, body=corpo, content_type=content_type)


def _registrar_formulario() -> None:
    responses.add(
        responses.GET, INDEX_URL, body=load_sample("tjrr", "cjsg/step_01_consulta.html"),
        content_type="text/html; charset=UTF-8",
    )


def _registrar_pagina_2() -> None:
    for sample in ("step_03_pagina_02.xml", "step_04_pagina_02_monocraticas.xml"):
        _registrar(load_sample("tjrr", f"cjsg/{sample}"), "text/xml; charset=UTF-8")


def _corpo(request) -> dict:
    return parse_qs(corpo_enviado(request), keep_blank_values=True)


def _headers_do_pedido(request, scraper) -> CaseInsensitiveDict:
    """Os headers que o download pôs no pedido, sem os da sessão e os que o ``requests`` calcula."""
    return CaseInsensitiveDict({
        k: v for k, v in request.headers.items()
        if scraper.session.headers.get(k) != v and k.lower() not in ("content-length", "cookie")
    })


@responses.activate(registry=OrderedRegistry)
def test_busca_e_paginacao_mandam_os_pedidos_do_navegador(mocker):
    """Os quatro pedidos de ``paginas=range(1, 3)``: formulário, busca e a página 2 de cada tabela, inteiros."""
    mocker.patch("time.sleep")
    _registrar_formulario()
    _registrar(load_sample("tjrr", "cjsg/step_02_search.html"))
    _registrar_pagina_2()

    scraper = jus.scraper("tjrr", politica=_POLITICA)
    df = scraper.cjsg("dano moral", paginas=range(1, 3))

    formulario, busca, acordaos, monocraticas = (c.request for c in responses.calls)
    assert [(r.method, r.url) for r in (formulario, busca, acordaos, monocraticas)] == [
        ("GET", INDEX_URL), ("POST", INDEX_URL), ("POST", INDEX_URL), ("POST", INDEX_URL),
    ]
    assert [timeout_enviado(r) for r in (formulario, busca, acordaos, monocraticas)] == [11, 22, 22, 22]
    assert _headers_do_pedido(formulario, scraper) == {}
    assert _corpo(busca) == _BUSCA
    assert _headers_do_pedido(busca, scraper) == _HEADERS_DA_BUSCA
    assert _corpo(acordaos) == _paginacao(_DTID, "10")
    assert _corpo(monocraticas) == _paginacao(_DTID2, "10")
    assert _headers_do_pedido(acordaos, scraper) == _HEADERS_AJAX
    assert len(df) == 40


@responses.activate(registry=OrderedRegistry)
def test_relator_marca_a_selecao_com_o_ajax_inteiro(mocker):
    """O AJAX do ``change`` de ``relatorList``, inteiro, no perfil do formulário; a busca segue com o ViewState novo."""
    mocker.patch("time.sleep")
    _registrar_formulario()
    _registrar(load_sample("tjrr", "cjsg/relator_ajax.xml"), "text/xml; charset=UTF-8")
    _registrar(load_sample("tjrr", "cjsg/no_results.html"))

    scraper = jus.scraper("tjrr", politica=_POLITICA)
    scraper.cjsg("dano moral", paginas=1, relator="ALMIRO PADILHA")

    _, ajax, busca = (c.request for c in responses.calls)
    assert _corpo(ajax) == {
        "javax.faces.partial.ajax": ["true"],
        "javax.faces.source": ["menuinicial:relatorList"],
        "javax.faces.partial.execute": ["menuinicial:relatorList"],
        "javax.faces.partial.render": ["menuinicial:labelListaRelator"],
        "javax.faces.behavior.event": ["change"],
        "javax.faces.partial.event": ["change"],
        "menuinicial": ["menuinicial"],
        "menuinicial:relatorList": [_RELATOR_ALMIRO],
        "javax.faces.ViewState": [_VIEWSTATE_DO_FORMULARIO],
    }
    assert _headers_do_pedido(ajax, scraper) == _HEADERS_AJAX
    assert timeout_enviado(ajax) == 11
    assert _corpo(busca) == {
        **_BUSCA,
        "menuinicial:relatorList": [_RELATOR_ALMIRO],
        "javax.faces.ViewState": [_VIEWSTATE_DO_AJAX],
    }


@responses.activate(registry=OrderedRegistry)
def test_relator_confirmado_sem_viewstate_novo_mantem_o_do_formulario(mocker):
    """relator_ajax.xml sem o ``update`` do ViewState: a busca vai com o ViewState do formulário."""
    mocker.patch("time.sleep")
    _registrar_formulario()
    sem_viewstate = re.sub(
        r'<update id="j_id1:javax\.faces\.ViewState:0">.*?</update>', "", load_sample("tjrr", "cjsg/relator_ajax.xml"),
    )
    assert "ViewState" not in sem_viewstate
    _registrar(sem_viewstate, "text/xml; charset=UTF-8")
    _registrar(load_sample("tjrr", "cjsg/no_results.html"))

    jus.scraper("tjrr").cjsg("dano moral", paginas=1, relator="ALMIRO PADILHA")

    assert _corpo(responses.calls[2].request)["javax.faces.ViewState"] == [_VIEWSTATE_DO_FORMULARIO]


@responses.activate(registry=OrderedRegistry)
def test_relator_desconhecido_cita_o_tjrr_na_mensagem(mocker):
    mocker.patch("time.sleep")
    _registrar_formulario()

    with pytest.raises(ValueError, match=r"^TJRR cjsg: relator 'ALMIRO PADILA' não está no formulário"):
        jus.scraper("tjrr").cjsg("dano moral", paginas=1, relator="ALMIRO PADILA")


@responses.activate(registry=OrderedRegistry)
def test_campo_de_pesquisa_sem_nome_levanta():
    """step_01_consulta.html com o campo ``consultaAtual`` sem ``name``: sem ele, a busca iria sem o termo."""
    responses.add(
        responses.GET, INDEX_URL,
        body=trocar(load_sample("tjrr", "cjsg/step_01_consulta.html"), 'name="menuinicial:j_idt28" ', ""),
        content_type="text/html; charset=UTF-8",
    )

    with pytest.raises(RuntimeError, match=r"pesquisa input \(id=consultaAtual\)"):
        jus.scraper("tjrr").cjsg("dano moral", paginas=1)


@responses.activate(registry=OrderedRegistry)
def test_busca_de_duas_paginas_pagina_com_o_formulario(mocker):
    """step_02_search.html com "(1 of 2)" nas duas tabelas: a página 2 também leva o ``formPesquisa`` inteiro."""
    mocker.patch("time.sleep")
    _registrar_formulario()
    html = trocar_todas(load_sample("tjrr", "cjsg/step_02_search.html"), "(1 of 1383)", "(1 of 2)")
    _registrar(trocar_todas(html, "(1 of 330)", "(1 of 2)"))
    _registrar_pagina_2()

    df = jus.scraper("tjrr").cjsg("dano moral")

    assert _corpo(responses.calls[2].request) == _paginacao(_DTID, "10")
    assert len(df) == 40


@responses.activate(registry=OrderedRegistry)
def test_busca_de_uma_pagina_nao_le_o_formulario_da_paginacao(mocker):
    """no_results.html ("(1 of 1)") sem o ViewState: sem página 2, o form da paginação não é lido nem exigido."""
    mocker.patch("time.sleep")
    _registrar_formulario()
    html = re.sub(r'<input type="hidden" name="javax\.faces\.ViewState"[^>]*>', "", load_sample(
        "tjrr", "cjsg/no_results.html",
    ))
    assert "javax.faces.ViewState" not in html
    _registrar(html)

    df = jus.scraper("tjrr").cjsg("juscraperprobeztzeroxyz")

    assert df.empty
    assert len(responses.calls) == 2


@pytest.mark.parametrize(("sleep_time", "espera"), [(0, False), (2.5, True)])
@responses.activate(registry=OrderedRegistry)
def test_intervalo_entre_os_pedidos_de_tabela(mocker, sleep_time, espera):
    """O ``sleep_time`` separa os pedidos de tabela da página 2; com 0, nenhum pedido espera."""
    sleep = mocker.patch("time.sleep")
    _registrar_formulario()
    _registrar(load_sample("tjrr", "cjsg/step_02_search.html"))
    _registrar_pagina_2()

    jus.scraper("tjrr", sleep_time=sleep_time).cjsg("dano moral", paginas=range(1, 3))

    esperas = [chamada.args[0] for chamada in sleep.call_args_list]
    if espera:
        assert len(esperas) == 2
        assert all(0 < s <= sleep_time for s in esperas)
    else:
        assert esperas == []


@responses.activate(registry=OrderedRegistry)
def test_retomada_grava_a_pasta_e_a_repeticao_nao_pede_nada(mocker, tmp_path):
    """A coleta das páginas 1 e 2 vai para a pasta; repetida, sai da pasta, sem requisição."""
    mocker.patch("time.sleep")
    _registrar_formulario()
    _registrar(load_sample("tjrr", "cjsg/step_02_search.html"))
    _registrar_pagina_2()
    scraper = jus.scraper("tjrr", sleep_time=0)

    primeira = scraper.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path)
    assert len(responses.calls) == 4
    segunda = scraper.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path)

    assert len(responses.calls) == 4
    assert len(primeira) == 40
    pd.testing.assert_frame_equal(segunda, primeira)


@responses.activate(registry=OrderedRegistry)
def test_erros_da_pagina_1_dizem_tribunal_etapa_e_url(mocker):
    """A busca que volta o formulário (step_01_consulta.html) no lugar dos resultados: o erro diz onde foi."""
    mocker.patch("time.sleep")
    _registrar_formulario()
    _registrar(load_sample("tjrr", "cjsg/step_01_consulta.html"))

    with pytest.raises(PaginaInesperadaError) as exc_info:
        jus.scraper("tjrr").cjsg("dano moral")

    assert (exc_info.value.tribunal, exc_info.value.pagina, exc_info.value.url) == ("TJRR", 1, INDEX_URL)


def _erro(exc_info) -> tuple:
    erro = exc_info.value
    return erro.tribunal, erro.etapa, erro.pagina, erro.url


@responses.activate(registry=OrderedRegistry)
def test_get_sem_o_formulario_diz_a_url(mocker):
    """O GET que volta a página de resultados (step_02_search.html) no lugar do formulário."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET, INDEX_URL, body=load_sample("tjrr", "cjsg/step_02_search.html"),
        content_type="text/html; charset=UTF-8",
    )

    with pytest.raises(PaginaInesperadaError) as exc_info:
        jus.scraper("tjrr").cjsg("dano moral", paginas=1)

    assert exc_info.value.url == INDEX_URL


@responses.activate(registry=OrderedRegistry)
def test_relator_sem_confirmacao_diz_a_url(mocker):
    mocker.patch("time.sleep")
    _registrar_formulario()
    _registrar("<?xml version='1.0'?><partial-response><changes/></partial-response>", "text/xml; charset=UTF-8")

    with pytest.raises(PaginaInesperadaError) as exc_info:
        jus.scraper("tjrr").cjsg("dano moral", paginas=1, relator="ALMIRO PADILHA")

    assert exc_info.value.url == INDEX_URL


def test_resposta_parcial_da_outra_tabela_diz_a_url():
    """step_04 (monocráticas) lido como a página 2 de acórdãos."""
    with pytest.raises(PaginaInesperadaError) as exc_info:
        _extract_cdata(load_sample("tjrr", "cjsg/step_04_pagina_02_monocraticas.xml"), _DTID, 2)

    assert (exc_info.value.pagina, exc_info.value.url) == (2, INDEX_URL)


def test_sem_paginador_o_erro_e_da_contagem():
    """single_page.html sem os paginadores."""
    html = re.sub(r'<span class="ui-paginator-current">[^<]*</span>', "", load_sample("tjrr", "cjsg/single_page.html"))

    with pytest.raises(PaginaInesperadaError) as exc_info:
        _get_total_pages(html)

    assert _erro(exc_info)[:2] == ("TJRR", "contagem")


def test_tabela_citada_sem_o_div_o_erro_e_da_contagem():
    """single_page.html sem o ``div`` de acórdãos, que o script do PrimeFaces ainda cita."""
    html = trocar(
        load_sample("tjrr", "cjsg/single_page.html"),
        '<div id="formPesquisa:j_idt155:dataTablePesquisa" class="ui-datatable ui-widget">',
        '<div class="ui-datatable ui-widget">',
    )

    with pytest.raises(PaginaInesperadaError) as exc_info:
        _datatables_with_pages(html, parse_html(html))

    assert _erro(exc_info)[:2] == ("TJRR", "contagem")


@responses.activate(registry=OrderedRegistry)
def test_pagina_de_resultados_sem_tabela_o_erro_e_da_contagem_da_pagina_1(mocker):
    """step_02_search.html sem as duas tabelas (os ids renomeados): sobra o ``formPesquisa``, sem paginador lido."""
    mocker.patch("time.sleep")
    _registrar_formulario()
    _registrar(re.sub(r":dataTablePesquisa2?(?!\w)", ":outraCoisa", load_sample("tjrr", "cjsg/step_02_search.html")))

    with pytest.raises(PaginaInesperadaError, match=r"^TJRR: a página de resultados não traz nenhuma tabela") as erro:
        jus.scraper("tjrr").cjsg("dano moral")

    assert _erro(erro) == ("TJRR", "contagem", 1, INDEX_URL)
