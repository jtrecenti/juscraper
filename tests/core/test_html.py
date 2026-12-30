"""Testes unitários dos helpers compartilhados de HTML (``juscraper.core.html``)."""
from __future__ import annotations

import ast
import warnings

import lxml.html
import pytest
from cssselect import HTMLTranslator
from lxml import etree

import juscraper.core.html as modulo_html
from juscraper.common.texto import traduzir_c1_cp1252
from juscraper.core.exceptions import HtmlForaDosLimitesError
from juscraper.core.failures import Destino, destino_da_falha, motivo_falha_ou_inesperada, repetir_resolve
from juscraper.core.html import (
    LIMITE_DO_HTML,
    HtmlElement,
    anexar_json,
    css_first,
    css_select,
    decodificar_html,
    element_classes,
    element_text,
    find_parent,
    fragmentos_html,
    inner_html,
    ler_json_anexado,
    parse_html,
    remover_elemento,
)
from juscraper.utils.pagination import PaginaEsperada, exigir_pagina
from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_da_arvore
from tests._helpers import load_sample_bytes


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
    assert parse_html("   \x00   ").tag == "html"
    assert parse_html(b"\xc2\xa0").tag == "html"
    assert element_text(parse_html(" \x85 "), strip=True) == "…"
    assert element_text(css_first(parse_html("Ação".encode("latin1")), "body")) == "Ação"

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


_MB = 1024 * 1024


def _arvore_sem_limites(dados: bytes) -> bytes:
    """Oráculo: a árvore lida com ``huge_tree=True``, sem os limites da libxml2."""
    texto = traduzir_c1_cp1252(decodificar_html(dados)).replace("\x00", "")
    parser = lxml.html.HTMLParser(encoding="utf-8", remove_comments=True, recover=True, huge_tree=True)
    return etree.tostring(lxml.html.document_fromstring(texto.encode("utf-8"), parser=parser))


def _profundidade(no: HtmlElement) -> int:
    return 1 + max((_profundidade(filho) for filho in no), default=0)


def _maior_texto(doc: HtmlElement) -> int:
    return max(len((t or "").encode()) for no in doc.iter() for t in (no.text, no.tail))


@pytest.mark.parametrize(
    ("sigla", "sample", "medida", "minimo"),
    [
        # Os recordes dos samples HTML do repositório em 14/12/2026 (`core/html.py`, docstring do módulo).
        ("_trf", "cpopg/detail_paginated.html", lambda dados: _profundidade(parse_html(dados)), 34),
        ("stm", "cjsg/results_normal_page_01.html", len, 1_100_000),
        ("tjmg", "cjsg/muitos_resultados.html", lambda dados: _maior_texto(parse_html(dados)), 57_000),
    ],
    ids=["mais-profunda", "maior", "maior-texto"],
)
def test_pagina_real_recordista_e_lida_inteira(sigla, sample, medida, minimo):
    """A página real mais profunda, a maior e a de maior nó de texto cabem nos limites, sem corte."""
    dados = load_sample_bytes(sigla, sample)
    doc = parse_html(dados)
    assert etree.tostring(doc) == _arvore_sem_limites(dados)
    assert medida(dados) >= minimo
    assert len(dados) * 20 < LIMITE_DO_HTML


def test_dentro_dos_limites_da_libxml2_le_tudo():
    # <html>, <body> e <p> entram na conta dos 256 níveis.
    profundo = "<div>" * 250 + '<p id="fundo">ok</p>'
    assert element_text(css_first(parse_html(profundo), "#fundo")) == "ok"
    texto = "<p id='t'>" + "a" * (9 * _MB) + "</p><p id='depois'>ok</p>"
    doc = parse_html(texto)
    assert len(element_text(css_first(doc, "#t"))) == 9 * _MB
    assert element_text(css_first(doc, "#depois")) == "ok"


_ONZE_MB = "a" * (11 * _MB)


@pytest.mark.parametrize(
    ("montar", "tambem_fragmentos"),
    [
        (lambda: "<div>" * 300 + '<p id="fundo">ok</p>', False),
        (lambda: "<div>" * 100_000 + '<p id="fundo">ok</p>', False),
        (lambda: "<p id='t'>" + _ONZE_MB + "</p><p id='depois'>ok</p>", True),
        # Limite antes do primeiro elemento: a libxml2 levanta ``ParserError`` ("Document is empty").
        (lambda: _ONZE_MB + "<p id='depois'>ok</p>", True),
        pytest.param(
            lambda: "<p title='" + _ONZE_MB + "'>x</p><p id='depois'>ok</p>", False,
            marks=pytest.mark.xfail(
                etree.LIBXML_VERSION < (2, 12), strict=True,
                reason="a libxml2 2.11 corta no atributo de 11 MB sem registrar erro "
                "(``core/html.py``, docstring do módulo)",
            ),
        ),
        (lambda: "<script>" + _ONZE_MB + "</script><p id='depois'>ok</p>", False),
    ],
    ids=["300-niveis", "100-mil-niveis", "texto-11mb", "texto-11mb-no-inicio", "atributo-11mb", "script-11mb"],
)
def test_html_alem_dos_limites_da_libxml2_e_recusado(montar, tambem_fragmentos):
    """Com ``recover=True`` a libxml2 corta em silêncio; ``parse_html`` e ``fragmentos_html`` levantam."""
    html = montar()
    with pytest.raises(HtmlForaDosLimitesError, match="parou de ler"):
        parse_html(html)
    if tambem_fragmentos:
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


def test_exigir_pagina_acrescenta_o_contexto_da_recusa(monkeypatch):
    monkeypatch.setattr(modulo_html, "LIMITE_DO_HTML", 10)
    lista = PaginaEsperada("TJXX", "cjsg", lambda html: css_first(parse_html(html), "table") is not None)
    with pytest.raises(HtmlForaDosLimitesError, match=r"^TJXX cjsg: a resposta de http://x foi recusada") as erro:
        exigir_pagina("<table><tr><td>1</td></tr></table>", lista, pagina=3, url="http://x")
    assert (erro.value.tribunal, erro.value.etapa, erro.value.pagina, erro.value.url) == ("TJXX", "cjsg", 3, "http://x")
    assert isinstance(erro.value.__cause__, HtmlForaDosLimitesError)


def test_err_no_memory_sem_nivel_fatal_tambem_recusa(mocker):
    """Na libxml2 2.12, o nó de texto acima de 10 MB só registra ``ERR_NO_MEMORY`` com nível ``ERROR``."""
    erro = mocker.Mock(level=etree.ErrorLevels.ERROR, type=etree.ErrorTypes.ERR_NO_MEMORY, line=1, column=9,
                       message="Memory allocation failed\n")
    mocker.patch.object(lxml.html, "HTMLParser", return_value=mocker.Mock(error_log=[erro]))
    mocker.patch.object(lxml.html, "document_fromstring", return_value=lxml.html.Element("html"))
    with pytest.raises(HtmlForaDosLimitesError, match="Memory allocation failed"):
        parse_html("<p>a</p>")


@pytest.fixture
def versao_da_libxml2(request, monkeypatch):
    """Simula a versão da libxml2 (parametrizada em ``versao``) e refaz a conferência da primeira leitura."""
    conferencia = modulo_html._avisar_libxml2_antiga  # noqa: SLF001 - o cache é o "uma vez só" sob teste
    conferencia.cache_clear()
    monkeypatch.setattr(etree, "LIBXML_VERSION", request.param)
    yield request.param
    conferencia.cache_clear()


@pytest.mark.parametrize("versao_da_libxml2", [(2, 9, 14), (2, 10, 3)], indirect=True)
def test_libxml2_anterior_a_2_11_avisa_uma_vez(versao_da_libxml2):
    """Com a libxml2 anterior à 2.11, que não foi medida, a primeira leitura avisa e segue lendo."""
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        doc = parse_html("<p>a</p>")
        parse_html(b"<p>b</p>")
        fragmentos_html("<p>c</p>")
    assert element_text(css_first(doc, "p")) == "a"
    assert len(avisos) == 1
    aviso = avisos[0]
    assert aviso.category is UserWarning
    assert f"libxml2 {'.'.join(map(str, versao_da_libxml2))}, anterior à 2.11" in str(aviso.message)
    assert "pip install --force-reinstall --only-binary lxml" in str(aviso.message)
    assert aviso.filename == __file__


@pytest.mark.parametrize("versao_da_libxml2", [(2, 11, 9), (2, 12, 10), (2, 13, 8), (2, 14, 0)], indirect=True)
@pytest.mark.usefixtures("versao_da_libxml2")
def test_libxml2_medida_nao_avisa():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        parse_html("<p>a</p>")


def test_nbsp_sem_ponto_e_virgula_sai_como_na_libxml2_2_14():
    """A 2.11 a 2.13 deixariam ``&nbsp`` no texto (nome do advogado no ``cposg`` do TJSP)."""
    doc = parse_html('<p id="a">&nbsp Fulano</p><p id="b">x&nbsp</p><a href="?a=1&nbsp=2&nbspx=3">l</a>')
    assert element_text(css_first(doc, "#a")) == "\xa0 Fulano"
    assert element_text(css_first(doc, "#b")) == "x\xa0"
    # Antes de ``=`` ou de letra, nem a 2.14 decodifica no atributo.
    assert [a.get("href") for a in css_select(doc, "a")] == ["?a=1&nbsp=2&nbspx=3"]
    assert fragmentos_html("a&nbsp<b>x</b>")[0] == "a\xa0"


_PARSERS_DO_LXML = {
    "fromstring", "document_fromstring", "fragment_fromstring", "fragments_fromstring",
    "HTMLParser", "XMLParser", "iterparse",
}


_LEEM_COM_O_LXML = {
    "core/html.py": "o próprio parser de HTML",
    "core/planilha.py": "o XML do .xlsx, que não é HTML: sem recover, o lxml levanta no XML cortado",
}


def test_so_core_html_chama_o_parser_do_lxml():
    """O parser chamado direto não teria o teto nem a conferência do corte.

    Os limites medidos estão no docstring de ``juscraper.core.html``.
    """
    achados = [
        f"{rel}:{no.lineno} {nome}"
        for rel, arvore in arvores_do_pacote().items()
        if rel not in _LEEM_COM_O_LXML
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Call) and (nome := nome_chamado(no)) in _PARSERS_DO_LXML
    ]
    assert achados == []


@pytest.mark.parametrize(
    "seletor", ["#a", "DIV#a", "span#a", "#falta", ".x", "div.x", "Span.x", ".x-y", "p.x", "._z", ".falta", "a.x"]
)
def test_seletor_simples_acha_os_mesmos_nos_que_o_do_cssselect(seletor):
    """O XPath próprio de ``#id`` e ``.classe`` dá os nós do ``cssselect``, na ordem da página e só descendentes."""
    doc = parse_html(
        "<div id=a class='x'><span id=a class=' y\t x\n'>1<b class='x x'>2</b></span><p id='a ' class=xx>3</p></div>"
        "<div class='x-y _z' id=''>4<p class='x-yz X'>5</p><!-- c --><o:p class=x id=A>6</o:p></div>"
        "<a name=a class>7</a>"
    )
    do_cssselect = etree.XPath(HTMLTranslator().css_to_xpath(seletor, prefix="descendant::"))
    for no in doc.iter():
        esperados = do_cssselect(no)
        assert css_select(no, seletor) == esperados
        assert css_first(no, seletor) is (esperados[0] if esperados else None)


def test_css_select_e_css_first():
    doc = parse_html('<div class="a"><div class="b"><span class="x">1</span><a href="#">2</a></div></div>')
    div_a = css_first(doc, "div.a")
    div_b = css_first(doc, "div.b")
    assert div_a is not None
    assert div_b is not None
    # ``css_first`` busca só descendentes (nunca o próprio nó), também no caminho rápido de tag simples.
    assert css_first(div_a, "div") is div_b
    assert css_first(div_a, "DIV") is div_b
    assert css_first(div_b, "div") is None
    assert element_text(css_first(doc, "a, span")) == "1"

    spans = css_select(doc, "div.a span.x")
    assert [element_text(s) for s in spans] == ["1"]
    assert element_text(css_first(doc, "span.x")) == "1"
    assert css_first(doc, "span.inexistente") is None
    assert modulo_html._compilar_css.cache_info().maxsize is not None  # noqa: SLF001 - garante cache limitado
    assert modulo_html._compilar_css_primeiro.cache_info().maxsize is not None  # noqa: SLF001 - garante cache limitado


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


def test_inner_html_escapa_o_texto_antes_do_primeiro_filho():
    """Como o ``decode_contents()`` do BeautifulSoup."""
    div = css_first(parse_html("<div>a &lt;b&gt; &amp; c <i>x &lt;y</i> z &lt;w</div>"), "div")
    assert div is not None

    assert inner_html(div) == "a &lt;b&gt; &amp; c <i>x &lt;y</i> z &lt;w"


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


def test_json_anexado_vai_e_volta_depois_do_fim_da_pagina():
    pagina = "<html><body>Acórdão</body></html>"
    valores = {"1": "Ementa com </script><b>acento</b> é\nlinha 2", "2": None, "3": {"caminho": "a/b.pdf"}}

    anexada = anexar_json(pagina, "juscraper-x", valores)

    assert ler_json_anexado(anexada, "juscraper-x") == valores
    assert ler_json_anexado(anexada, "juscraper-y") is None


def test_json_anexado_mantem_o_formato_das_paginas_ja_salvas():
    esperado = '<p></p><script type="application/json" id="juscraper-x">{"1": "é <\\/script>"}</script>'
    assert anexar_json("<p></p>", "juscraper-x", {"1": "é </script>"}) == esperado


def test_json_anexado_junta_os_scripts_do_mesmo_id():
    pagina = anexar_json("<html></html>", "juscraper-x", {"1": "a", "2": None})
    pagina = anexar_json(pagina, "juscraper-y", {"1": "outro"})
    pagina = anexar_json(pagina, "juscraper-x", {"2": "b"})

    assert ler_json_anexado(pagina, "juscraper-x") == {"1": "a", "2": "b"}
    assert ler_json_anexado(pagina, "juscraper-y") == {"1": "outro"}


def test_json_anexado_vazio_difere_da_pagina_sem_script():
    assert ler_json_anexado(anexar_json("<html></html>", "juscraper-x", {}), "juscraper-x") == {}
    assert ler_json_anexado("<html></html>", "juscraper-x") is None
