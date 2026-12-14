"""Helpers compartilhados de leitura de HTML com ``lxml.html`` e ``cssselect``.

Substituem o ``BeautifulSoup(..., "html.parser")`` nas rotas quentes de parse
e conferência de páginas HTML, mantendo a tolerância a fragmentos legados
(``<td>``/``<tr>`` fora de ``<table>``) e a semântica de extração de texto com
árvore nativa em C (``libxml2``).
"""
from __future__ import annotations

import functools
import re
from collections.abc import Callable, Iterator
from typing import TypeVar, cast

import lxml.html
from cssselect import HTMLTranslator
from lxml import etree

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import HtmlForaDosLimitesError

HtmlElement = lxml.html.HtmlElement

_CSS_TRANSLATOR = HTMLTranslator()

_MB = 1024 * 1024

LIMITE_DO_HTML = 50 * _MB
"""Maior HTML, em bytes, que :func:`parse_html` e :func:`fragmentos_html` leem.

Nenhum limite da ``libxml2`` cobre o documento inteiro, e a árvore ocupa
várias vezes o HTML; o valor sai da maior página real medida, com folga
(números em ``CONTRIBUTING.md`` > **Leitura de HTML** > **Limites da leitura**).
"""

# A mais antiga medida: a das wheels de Windows do lxml (2.11.9). As de Linux e
# macOS trazem a 2.14, e o lxml compilado sobre a libxml2 do sistema (distribuição
# Linux, conda) pode trazer outra (CONTRIBUTING.md > Leitura de HTML > Versão da libxml2).
_LIBXML2_MINIMA = (2, 11, 0)

# ``&nbsp`` sem ponto e vírgula (o TJSP o põe antes do nome do advogado): a
# libxml2 2.14 o decodifica, e as anteriores o deixam no texto. Seguido de
# letra, dígito ou ``=``, fica como está: a 2.14 o decodifica no texto, mas não
# no atributo (``?a=1&nbspx=2``), e só o parser sabe qual dos dois é.
_NBSP_SEM_PONTO_E_VIRGULA = re.compile(r"&nbsp(?![;A-Za-z0-9=])")

_T = TypeVar("_T")


@functools.cache
def _avisar_libxml2_antiga() -> None:
    """Avisa, na primeira leitura, que a ``libxml2`` é anterior à 2.11, a mais antiga medida."""
    versao = etree.LIBXML_VERSION
    if versao >= _LIBXML2_MINIMA:
        return
    avisar(
        f"O lxml instalado usa a libxml2 {'.'.join(map(str, versao))}, anterior à 2.11, a mais "
        "antiga com que o juscraper mede a leitura de HTML, e as páginas podem ser lidas de "
        "outro jeito (texto diferente ou página recusada). A wheel do lxml no PyPI traz uma "
        "libxml2 medida: pip install --force-reinstall --only-binary lxml 'lxml>=6.0'"
    )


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
    :data:`LIMITE_DO_HTML` (``CONTRIBUTING.md`` > **Leitura de HTML** >
    **Limites da leitura**).

    Raises:
        HtmlForaDosLimitesError: ``origem`` passa de :data:`LIMITE_DO_HTML`,
            ou a ``libxml2`` parou de ler antes do fim (aninhamento além de
            256 níveis, nó de texto ou atributo com mais de 10 MB).
    """
    if isinstance(origem, lxml.html.HtmlElement):
        return origem
    return _ler(origem, lxml.html.document_fromstring, lambda: lxml.html.Element("html"))


def fragmentos_html(origem: str | bytes) -> list[str | HtmlElement]:
    """Lê ``origem`` como fragmentos (texto solto e elementos), com os limites de :func:`parse_html`.

    É o ``lxml.html.fragments_fromstring`` para a resposta que não é página,
    como a ementa completa do TJPR: devolve ``[]`` para ``origem`` vazia.

    Raises:
        HtmlForaDosLimitesError: Nos mesmos casos de :func:`parse_html`.
    """
    return _ler(origem, lxml.html.fragments_fromstring, list)


def _ler(origem: str | bytes, ler: Callable[..., _T], vazio: Callable[[], _T]) -> _T:
    """Prepara ``origem``, lê com ``ler`` e confere que a ``libxml2`` leu até o fim.

    O tamanho é conferido antes de decodificar, para não copiar o texto
    recusado, e de novo nos bytes UTF-8 que o parser recebe, que crescem com
    acentos (``str``) e com a conversão de latin-1. Com ``recover=True``, a
    ``libxml2`` que para num limite não levanta: devolve o que leu até ali
    (ou nada, com ``ParserError``), e só o ``error_log`` registra a parada.
    Da ``libxml2`` 2.13 em diante, todo limite registra um erro ``FATAL``. O
    ``ERR_NO_MEMORY`` fica na regra pela 2.11 (a das wheels de Windows) e pela
    2.12, que, no nó de texto acima do limite, registram esse tipo sem o nível
    ``FATAL``: sem ele, o corte seria silencioso. O ``&nbsp`` sem ponto e
    vírgula ganha o ponto e vírgula antes do parse, para sair igual em todas
    as versões (``CONTRIBUTING.md`` > **Leitura de HTML** > **Versão da libxml2**).
    """
    _avisar_libxml2_antiga()
    _exigir_tamanho(len(origem))
    texto = decodificar_html(origem)
    if "\x00" in texto:
        texto = texto.replace("\x00", "")
    if "&nbsp" in texto:
        texto = _NBSP_SEM_PONTO_E_VIRGULA.sub("&nbsp;", texto)
    if not texto or texto.isspace():
        return vazio()
    dados = texto.encode("utf-8")
    _exigir_tamanho(len(dados))
    parser = lxml.html.HTMLParser(encoding="utf-8", remove_comments=True, recover=True)
    try:
        lido = ler(dados, parser=parser)
    except etree.ParserError:
        lido = vazio()
    for erro in parser.error_log:
        if erro.level == etree.ErrorLevels.FATAL or erro.type == etree.ErrorTypes.ERR_NO_MEMORY:
            raise HtmlForaDosLimitesError(
                f"A libxml2 parou de ler o HTML (linha {erro.line}, coluna {erro.column}): "
                f"{erro.message.strip()}. A resposta foi recusada para não perder em silêncio "
                "o conteúdo depois desse ponto."
            )
    return lido


def _exigir_tamanho(n_bytes: int) -> None:
    if n_bytes > LIMITE_DO_HTML:
        raise HtmlForaDosLimitesError(
            f"O HTML tem {n_bytes / _MB:.1f} MB, acima do limite de {LIMITE_DO_HTML / _MB:.1f} MB "
            "que a leitura aceita; a resposta foi recusada antes do parse."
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
