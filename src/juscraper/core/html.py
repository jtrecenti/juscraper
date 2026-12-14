"""Helpers compartilhados de leitura de HTML com ``lxml.html`` e ``cssselect``.

Substituem o ``BeautifulSoup(..., "html.parser")`` nas rotas quentes de parse
e conferência de páginas HTML, mantendo a tolerância a fragmentos legados
(``<td>``/``<tr>`` fora de ``<table>``) e a semântica de extração de texto com
árvore nativa em C (``libxml2``).
"""
from __future__ import annotations

import functools
from collections.abc import Iterator
from typing import cast

import lxml.html
from cssselect import HTMLTranslator
from lxml import etree

from juscraper.core.exceptions import HtmlForaDosLimitesError

HtmlElement = lxml.html.HtmlElement

_CSS_TRANSLATOR = HTMLTranslator()

_MB = 1024 * 1024

LIMITE_DO_HTML = 50 * _MB
"""Maior HTML, em bytes, que :func:`parse_html` lê.

A árvore da ``libxml2`` ocupa de 8 a 10 vezes o tamanho do HTML (medido em
14/12/2026: 20 MB de entrada, 210 MB a mais de memória), e nenhum limite da
``libxml2`` cobre o tamanho do documento inteiro. A maior página real medida
tem 1,6 MB (``cjsg`` do STM, ao vivo); 50 MB dão folga de 30 vezes e seguram o
pico perto de 0,5 GB.
"""


def decodificar_html(conteudo: str | bytes) -> str:
    """Converte ``conteudo`` em ``str`` (UTF-8 com fallback para latin-1)."""
    if isinstance(conteudo, str):
        return conteudo
    try:
        return conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return conteudo.decode("latin1")


def parse_html(origem: str | bytes | HtmlElement) -> HtmlElement:
    """Devolve a árvore ``lxml.html`` de ``origem``, sem reparsear se já for ``HtmlElement``.

    Lê com os limites padrão da ``libxml2`` (``huge_tree`` desligado) e
    recusa, em vez de cortar em silêncio, o HTML que passa deles ou de
    :data:`LIMITE_DO_HTML` (números em ``CONTRIBUTING.md`` > **Leitura de
    HTML**).

    Raises:
        HtmlForaDosLimitesError: ``origem`` tem mais de :data:`LIMITE_DO_HTML`
            bytes (ou caracteres, se ``str``), ou a ``libxml2`` parou de ler
            num limite de recursos (aninhamento além de 256 níveis, nó de
            texto ou atributo com mais de 10 MB).
    """
    if isinstance(origem, lxml.html.HtmlElement):
        return origem
    if len(origem) > LIMITE_DO_HTML:
        raise HtmlForaDosLimitesError(
            f"O HTML tem {len(origem) / _MB:.0f} MB, acima do limite de {LIMITE_DO_HTML // _MB} MB "
            "que a leitura aceita; a resposta foi recusada antes do parse."
        )
    texto = decodificar_html(origem)
    if "\x00" in texto:
        texto = texto.replace("\x00", "")
    if not texto.strip():
        return lxml.html.Element("html")
    parser = lxml.html.HTMLParser(encoding="utf-8", remove_comments=True, recover=True)
    try:
        doc = lxml.html.document_fromstring(texto.encode("utf-8"), parser=parser)
    except etree.ParserError:
        doc = lxml.html.Element("html")
    _exigir_dentro_dos_limites(parser)
    return doc


def _exigir_dentro_dos_limites(parser: lxml.html.HTMLParser) -> None:
    """Levanta se a ``libxml2`` cortou a árvore num limite de recursos.

    Com ``recover=True``, o corte não levanta: a árvore volta com o que foi
    lido até o limite (ou vazia, com ``ParserError``, se o limite veio antes
    do primeiro elemento), e só o ``error_log`` registra o erro.
    """
    for erro in parser.error_log:
        if erro.type == etree.ErrorTypes.ERR_RESOURCE_LIMIT:
            raise HtmlForaDosLimitesError(
                f"A libxml2 parou de ler o HTML num limite de recursos (linha {erro.line}, "
                f"coluna {erro.column}): {erro.message.strip()}. A resposta foi recusada para "
                "não perder em silêncio o conteúdo depois do limite."
            )


@functools.cache
def _compilar_css(seletor: str) -> etree.XPath:
    """Compila um seletor CSS em XPath descendente (mesma semântica de ``Tag.select``)."""
    return etree.XPath(_CSS_TRANSLATOR.css_to_xpath(seletor, prefix="descendant::"))


def css_select(node: HtmlElement, seletor: str) -> list[HtmlElement]:
    """Todos os descendentes de ``node`` que casam com ``seletor`` CSS."""
    return cast("list[HtmlElement]", _compilar_css(seletor)(node))


def css_first(node: HtmlElement, seletor: str) -> HtmlElement | None:
    """Primeiro descendente de ``node`` que casa com ``seletor`` CSS, ou ``None``."""
    achados = css_select(node, seletor)
    return achados[0] if achados else None


_TAGS_SEM_TEXTO = frozenset({"script", "style"})


def _textos_visiveis(node: HtmlElement) -> Iterator[str]:
    """Textos de ``node`` ignorando o conteúdo interno de ``<script>`` e ``<style>``."""
    if node.text:
        yield node.text
    for filho in node:
        if filho.tag not in _TAGS_SEM_TEXTO:
            yield from _textos_visiveis(filho)
        if filho.tail:
            yield filho.tail


def _juntar_textos(textos: Iterator[str], separator: str, *, strip: bool) -> str:
    if strip:
        return separator.join(parte for texto in textos if (parte := texto.strip()))
    return separator.join(textos)


def element_text(node: HtmlElement | None, separator: str = "", *, strip: bool = False) -> str:
    """Texto de ``node``, com a semântica de ``BeautifulSoup.Tag.get_text``."""
    if node is None:
        return ""
    if len(node) == 0:
        texto = node.text or ""
        return texto.strip() if strip else texto
    if node.tag not in _TAGS_SEM_TEXTO and next(node.iter("script", "style"), None) is not None:
        return _juntar_textos(_textos_visiveis(node), separator, strip=strip)
    if not strip and not separator:
        return node.text_content()
    return _juntar_textos(node.itertext(), separator, strip=strip)


def element_classes(node: HtmlElement) -> list[str]:
    """Lista de classes CSS de ``node`` (vazia sem atributo ``class``)."""
    return (node.get("class") or "").split()


def inner_html(node: HtmlElement) -> str:
    """HTML interno dos filhos de ``node``, equivalente a ``Tag.decode_contents()``."""
    partes: list[str] = [node.text] if node.text else []
    partes.extend(lxml.html.tostring(filho, encoding="unicode") for filho in node)
    return "".join(partes)


def find_parent(node: HtmlElement, tag: str) -> HtmlElement | None:
    """Primeiro ancestral de ``node`` com nome de tag igual a ``tag``."""
    atual = node.getparent()
    while atual is not None:
        if atual.tag == tag:
            return atual
        atual = atual.getparent()
    return None


def remover_elemento(node: HtmlElement) -> None:
    """Remove ``node`` da árvore preservando ``node.tail``, como ``Tag.decompose()``."""
    parent = node.getparent()
    if parent is None:
        return
    if node.tail:
        anterior = node.getprevious()
        if anterior is not None:
            anterior.tail = (anterior.tail or "") + node.tail
        else:
            parent.text = (parent.text or "") + node.tail
    parent.remove(node)
