"""Testes unitários dos helpers compartilhados de HTML (``juscraper.core.html``)."""
from __future__ import annotations

import lxml.html
from lxml import etree

from juscraper.core.html import (
    HtmlElement,
    css_first,
    css_select,
    decodificar_html,
    element_classes,
    element_text,
    find_parent,
    inner_html,
    parse_html,
    remover_elemento,
)


def test_decodificar_html_str_utf8_e_latin1():
    assert decodificar_html("Acórdão") == "Acórdão"
    assert decodificar_html("Acórdão".encode()) == "Acórdão"
    assert decodificar_html("Acórdão".encode("latin1")) == "Acórdão"


def test_parse_html_reaproveita_elemento_e_tolera_casos_limite(mocker):
    doc = parse_html("<div><p>Olá</p></div>")
    assert isinstance(doc, HtmlElement)
    assert parse_html(doc) is doc

    assert parse_html("").tag == "html"
    assert parse_html("   \n\t ").tag == "html"

    com_nulo = parse_html("<div>a\x00b</div>")
    assert element_text(css_first(com_nulo, "div")) == "ab"

    xhtml = '<?xml version="1.0" encoding="ISO-8859-1"?><html><body><p>Ação</p></body></html>'
    assert element_text(css_first(parse_html(xhtml), "p")) == "Ação"

    # Fragmento legado com <td> fora de <table> (portais eSAJ/JSF).
    td = css_first(parse_html('<td class="info">Resultados 1 a 20 de 45</td>'), "td.info")
    assert td is not None
    assert element_text(td, strip=True) == "Resultados 1 a 20 de 45"

    # Árvore profundamente aninhada (>256 níveis): exige huge_tree=True na libxml2.
    profundo = "<div>" * 300 + '<p id="fundo">ok</p>' + "</div>" * 300
    assert element_text(css_first(parse_html(profundo), "#fundo")) == "ok"

    mocker.patch.object(lxml.html, "document_fromstring", side_effect=etree.ParserError("falha"))
    assert parse_html("<p>x</p>").tag == "html"


def test_css_select_e_css_first():
    doc = parse_html('<div class="a"><span class="x">1</span><span class="x">2</span></div>')
    spans = css_select(doc, "div.a span.x")
    assert [element_text(s) for s in spans] == ["1", "2"]
    assert element_text(css_first(doc, "span.x")) == "1"
    assert css_first(doc, "span.inexistente") is None


def test_element_text_opcoes():
    doc = parse_html("<div>  A <b>  B  </b>   C  </div>")
    div = css_first(doc, "div")
    assert element_text(None) == ""
    assert element_text(div) == "  A   B     C  "
    assert element_text(div, " ", strip=True) == "A B C"
    assert element_text(div, "|", strip=False) == "  A |  B  |   C  "
    assert element_text(div, strip=True) == "ABC"

    com_estilo = parse_html("<div>A <style>.x{}</style><script>var y=1;</script> B</div>")
    div_estilo = css_first(com_estilo, "div")
    script = css_first(com_estilo, "script")
    assert element_text(div_estilo, " ", strip=True) == "A B"
    assert element_text(div_estilo, " ") == "A   B"
    assert element_text(script) == "var y=1;"


def test_element_classes_inner_html_e_find_parent():
    doc = parse_html('<section><div class="foo bar">Oi <b>mundo</b>!</div><span>x</span></section>')
    div = css_first(doc, "div")
    span = css_first(doc, "span")
    b = css_first(doc, "b")
    assert div is not None
    assert span is not None
    assert b is not None

    assert element_classes(div) == ["foo", "bar"]
    assert element_classes(span) == []
    assert inner_html(div) == "Oi <b>mundo</b>!"
    assert find_parent(b, "section") is css_first(doc, "section")
    assert find_parent(b, "table") is None


def test_remover_elemento_preserva_tail():
    solto = lxml.html.Element("div")
    remover_elemento(solto)  # sem pai: no-op

    doc = parse_html("<div><b>A</b> cauda1 <i>B</i> cauda2 <u>C</u></div>")
    div = css_first(doc, "div")
    assert div is not None
    b = css_first(div, "b")
    i = css_first(div, "i")
    u = css_first(div, "u")
    assert b is not None
    assert i is not None
    assert u is not None

    remover_elemento(b)
    assert element_text(div, " ", strip=True) == "cauda1 B cauda2 C"

    remover_elemento(i)
    assert " ".join(element_text(div, " ", strip=True).split()) == "cauda1 cauda2 C"

    remover_elemento(u)
    assert " ".join(element_text(div, " ", strip=True).split()) == "cauda1 cauda2"
