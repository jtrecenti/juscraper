"""Testes unitários dos helpers compartilhados de HTML (``juscraper.core.html``)."""
from __future__ import annotations

from pathlib import Path

import lxml.html
import pytest
from lxml import etree

import juscraper.core.html as modulo_html
from juscraper.core.exceptions import HtmlForaDosLimitesError
from juscraper.core.failures import Destino, destino_da_falha, motivo_falha_ou_inesperada, repetir_resolve
from juscraper.core.html import (
    LIMITE_DO_HTML,
    HtmlElement,
    css_first,
    css_select,
    decodificar_html,
    element_classes,
    element_text,
    find_parent,
    fragmentos_html,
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

    mocker.patch.object(lxml.html, "document_fromstring", side_effect=etree.ParserError("falha"))
    assert parse_html("<p>x</p>").tag == "html"


_TESTS = Path(__file__).resolve().parents[1]
_MB = 1024 * 1024


def _arvore_sem_limites(caminho: Path) -> bytes:
    """Oráculo: a árvore lida com ``huge_tree=True``, sem os limites da libxml2."""
    texto = modulo_html.decodificar_html(caminho.read_bytes())
    parser = lxml.html.HTMLParser(encoding="utf-8", remove_comments=True, recover=True, huge_tree=True)
    return etree.tostring(lxml.html.document_fromstring(texto.encode("utf-8"), parser=parser))


def _profundidade(no: HtmlElement) -> int:
    return 1 + max((_profundidade(filho) for filho in no), default=0)


@pytest.mark.parametrize(
    ("sample", "medida", "minimo"),
    [
        # Os recordes dos samples HTML do repositório em 14/12/2026 (CONTRIBUTING > Leitura de HTML).
        ("_trf/samples/cpopg/detail_paginated.html", "profundidade", 34),
        ("stm/samples/cjsg/results_normal_page_01.html", "bytes", 1_100_000),
        ("tjmg/samples/cjsg/muitos_resultados.html", "maior texto", 57_000),
    ],
)
def test_pagina_real_recordista_e_lida_inteira(sample, medida, minimo):
    """A página real mais profunda, a maior e a de maior nó de texto cabem nos limites, sem corte."""
    caminho = _TESTS / sample
    doc = parse_html(caminho.read_bytes())
    assert etree.tostring(doc) == _arvore_sem_limites(caminho)
    valor = {
        "profundidade": _profundidade(doc),
        "bytes": caminho.stat().st_size,
        "maior texto": max(len((t or "").encode()) for no in doc.iter() for t in (no.text, no.tail)),
    }[medida]
    assert valor >= minimo
    assert caminho.stat().st_size * 20 < LIMITE_DO_HTML


def test_dentro_dos_limites_da_libxml2_le_tudo():
    # <html>, <body> e <p> entram na conta dos 256 níveis.
    profundo = "<div>" * 250 + '<p id="fundo">ok</p>'
    assert element_text(css_first(parse_html(profundo), "#fundo")) == "ok"
    texto = "<p id='t'>" + "a" * (9 * _MB) + "</p><p id='depois'>ok</p>"
    doc = parse_html(texto)
    assert len(element_text(css_first(doc, "#t"))) == 9 * _MB
    assert element_text(css_first(doc, "#depois")) == "ok"


@pytest.mark.parametrize(
    "html",
    [
        "<div>" * 300 + '<p id="fundo">ok</p>',
        "<div>" * 100_000 + '<p id="fundo">ok</p>',
        "<p id='t'>" + "a" * (11 * _MB) + "</p><p id='depois'>ok</p>",
        # Limite antes do primeiro elemento: a libxml2 levanta ``ParserError`` ("Document is empty").
        "a" * (11 * _MB) + "<p id='depois'>ok</p>",
        "<p title='" + "a" * (11 * _MB) + "'>x</p><p id='depois'>ok</p>",
        "<script>" + "a" * (11 * _MB) + "</script><p id='depois'>ok</p>",
    ],
    ids=["300-niveis", "100-mil-niveis", "texto-11mb", "texto-11mb-no-inicio", "atributo-11mb", "script-11mb"],
)
def test_html_alem_dos_limites_da_libxml2_e_recusado(html):
    """Com ``recover=True`` a libxml2 corta em silêncio; ``parse_html`` e ``fragmentos_html`` levantam."""
    with pytest.raises(HtmlForaDosLimitesError, match="parou de ler"):
        parse_html(html)
    with pytest.raises(HtmlForaDosLimitesError, match="parou de ler"):
        fragmentos_html(html)


def test_fragmentos_html_le_texto_solto_e_elementos():
    assert fragmentos_html("  ") == []
    texto, span = fragmentos_html("DANO<span class='high'>S</span> MORAIS")
    assert texto == "DANO"
    assert isinstance(span, HtmlElement)
    assert (element_text(span), span.tail) == ("S", " MORAIS")


def test_html_maior_que_o_limite_e_recusado_antes_do_parse(monkeypatch, mocker):
    monkeypatch.setattr(modulo_html, "LIMITE_DO_HTML", 1000)
    parse = mocker.spy(lxml.html, "document_fromstring")
    assert element_text(css_first(parse_html("<p>" + "a" * 990 + "</p>"), "p")) == "a" * 990
    for origem in ("<p>" + "a" * 1000 + "</p>", ("<p>" + "a" * 1000 + "</p>").encode()):
        with pytest.raises(HtmlForaDosLimitesError, match="acima do limite"):
            parse_html(origem)
        with pytest.raises(HtmlForaDosLimitesError, match="acima do limite"):
            fragmentos_html(origem)
    # Em ``str``, o limite vale também para os bytes UTF-8 que o parser recebe.
    with pytest.raises(HtmlForaDosLimitesError, match="acima do limite"):
        parse_html("<p>" + "ç" * 600 + "</p>")
    assert parse.call_count == 1


def test_html_fora_dos_limites_segue_a_matriz_de_falhas():
    """Recusa vira a linha ``resposta_inesperada`` e, no laço de páginas, ``ColetaParcialError``."""
    erro = HtmlForaDosLimitesError("O HTML tem 60 MB")
    assert (erro.tribunal, erro.etapa) == ("", "leitura do HTML")
    assert destino_da_falha(erro) is Destino.LINHA
    assert motivo_falha_ou_inesperada(erro) == "resposta_inesperada"
    assert repetir_resolve(erro)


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
