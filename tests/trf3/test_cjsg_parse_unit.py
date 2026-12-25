"""Unit tests for the TRF3 ``cjsg`` parser details the contracts do not pin.

The ``informacoes-basicas`` fragments copy the markup of the first item of
``results_normal_page_01.html``; only the extra span is added by hand.
"""
from __future__ import annotations

import pytest

import juscraper as jus
from juscraper.core.html import HtmlElement, css_first, parse_html
from juscraper.courts.trf3.cjsg_parse import _informacoes_basicas, _texto_com_quebras
from tests._helpers import trocar_todas
from tests.trf3._cjsg_mock import sample


def _item(*extras: str) -> HtmlElement:
    spans = "".join(f'<span class="info">{texto}</span>' for texto in extras)
    html = (
        '<li class="acordao-retorno"><div class="informacoes-basicas">'
        '<span class="info">AI - AGRAVO DE INSTRUMENTO</span>'
        '<span class="info">3ª Turma</span>'
        '<span class="info">\n    Desembargador Federal NERY DA COSTA JUNIOR\n</span>'
        f"{spans}"
        '<span class="info">DJEN DATA: 07/07/2026</span>'
        '<span class="info">Julgamento: 30/06/2026</span>'
        "</div></li>"
    )
    item = css_first(parse_html(html), "li")
    assert item is not None
    return item


def test_relator_acordao_reconhecido_pelo_titulo_de_magistrado():
    info = _informacoes_basicas(_item("\n Desembargadora Federal CONSUELO YATSUDA MOROMIZATO YOSHIDA \n"))
    assert info["relator_acordao"] == "Desembargadora Federal CONSUELO YATSUDA MOROMIZATO YOSHIDA"
    assert info["data_publicacao"] == "07/07/2026"
    assert info["data_julgamento"] == "30/06/2026"


@pytest.mark.parametrize("titulo", ["Juíza Federal Convocada", "JUIZ CONVOCADO", "DESEMBARGADOR FEDERAL"])
def test_relator_acordao_aceita_os_titulos_observados(titulo):
    assert _informacoes_basicas(_item(f"{titulo} FULANO"))["relator_acordao"] == f"{titulo} FULANO"


def test_span_sem_rotulo_conhecido_nao_vira_relator_acordao():
    """An unknown span is dropped instead of being taken as the relator para acórdão."""
    info = _informacoes_basicas(_item("Tema 106 do STJ"))
    assert info["relator_acordao"] is None
    assert info["relator"] == "Desembargador Federal NERY DA COSTA JUNIOR"


def test_span_desconhecido_nao_se_junta_ao_relator_acordao():
    info = _informacoes_basicas(_item("Desembargadora Federal CONSUELO YOSHIDA", "Tema 106 do STJ"))
    assert info["relator_acordao"] == "Desembargadora Federal CONSUELO YOSHIDA"


def test_ementa_nao_parte_o_termo_destacado_da_pontuacao():
    """``<em>MEDICAMENTO</em>.`` must stay glued: a ``get_text`` separator would yield ``MEDICAMENTO .``."""
    df = jus.scraper("trf3").cjsg_parse([sample("results_normal_page_01.html").decode("utf-8")])

    ementas = " ".join(df["ementa"])
    assert "FORNECIMENTO DE MEDICAMENTO. ASTREINTES" in ementas
    assert "MEDICAMENTO ." not in ementas


def test_br_seguidos_viram_uma_linha_em_branco() -> None:
    """Os ``<br>`` em sequência entre os parágrafos da ementa viram uma linha em branco, não várias."""
    df = jus.scraper("trf3").cjsg_parse([sample("single_page.html").decode("utf-8")])

    # No HTML, três ``<br>`` separam a linha do fiscal da lei do título "Ementa".
    assert "FISCAL DA LEI: MINISTERIO PUBLICO FEDERAL - PR/SP\n\nEmenta\n\nPROCESSO CIVIL." in df.iloc[0]["ementa"]


@pytest.mark.parametrize(
    "nome",
    [
        "acordaos_2012.html",
        "monocraticas_page_01.html",
        "monocraticas_turmas_recursais_page_01.html",
        "results_normal_page_01.html",
        "results_normal_page_02.html",
        "single_page.html",
        "turmas_recursais_page_01.html",
    ],
)
def test_nenhum_bloco_tem_mais_de_uma_linha_em_branco_seguida(nome: str) -> None:
    """Em todas as páginas capturadas, ementa e inteiro teor não têm duas linhas em branco seguidas."""
    df = jus.scraper("trf3").cjsg_parse([sample(nome).decode("utf-8")])

    textos = [t for coluna in ("ementa", "decisao", "inteiro_teor") for t in df[coluna] if isinstance(t, str)]
    assert textos
    assert not any("\n\n\n" in t for t in textos)


def test_acordao_inteiro_do_sistema_antigo_fica_no_inteiro_teor() -> None:
    """O que separa é o texto, e não o sistema: 3 dos 4.160 acórdãos lidos fora do PJe vinham inteiros (#1344)."""
    numero = "0000164-41.2007.4.03.6000"
    inicio = '<span class="info info-acordao">'
    html = sample("acordaos_2012.html").decode("utf-8")
    assert inicio in html

    df = jus.scraper("trf3").cjsg_parse([html.replace(inicio, f"{inicio}APELAÇÃO CÍVEL (198) Nº {numero} ", 1)])

    df = df.set_index("processo")
    assert str(df.loc[numero, "inteiro_teor"]).startswith("APELAÇÃO CÍVEL (198)")
    assert df.loc[numero, "decisao"] is None
    assert df.drop(numero)["inteiro_teor"].isna().all()
    assert df.drop(numero)["decisao"].notna().all()


def test_titulo_de_base_desconhecida_deixa_base_vazia_e_le_os_documentos() -> None:
    """Uma base com título que o parser não conhece sai ``None``, sem derrubar a leitura da página."""
    html = sample("results_normal_page_01.html").decode("utf-8")
    html = trocar_todas(html, "Pesquisa de Jurisprudência - Base TRF3", "Pesquisa de Jurisprudência - Base Nova")

    df = jus.scraper("trf3").cjsg_parse([html])

    assert len(df) == 10
    assert df["base"].isna().all()
    assert df["processo"].notna().all()


@pytest.mark.parametrize(
    ("html", "esperado"),
    [
        ("<div>  texto   sem br  </div>", "texto sem br"),
        ("<div><br>  <br><br></div>", None),
        ("<div><br><br>  linha 1 <br><br><br> linha 2 <br> <em>fim</em>.<br><br></div>", "linha 1\n\nlinha 2\nfim."),
    ],
)
def test_texto_com_quebras_casos_limite(html: str, esperado: str | None) -> None:
    """Sem ``<br>``, só espaços/``<br>`` e sequências de ``<br>`` nas bordas e no meio."""
    assert _texto_com_quebras(css_first(parse_html(html), "div")) == esperado
