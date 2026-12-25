r"""Helpers compartilhados de leitura de HTML com ``lxml.html`` e ``cssselect``.

Substituem o ``BeautifulSoup(..., "html.parser")`` nas rotas quentes de parse
e conferência de páginas HTML, mantendo a tolerância a fragmentos legados
(``<td>``/``<tr>`` fora de ``<table>``) e a semântica de extração de texto com
árvore nativa em C (``libxml2``).

Armadilhas do ``lxml`` que já morderam parsers do pacote:

- ``bool(elem)`` testa ``len(elem) > 0`` (``False`` para elemento sem filhos,
  mesmo com texto) e levanta ``FutureWarning``: testar sempre ``elem is not None``.
- ``elem.itertext()`` e ``elem.text_content()`` incluem o conteúdo de ``<style>`` e
  ``<script>`` (o CSS já vazou no nome de partes do PJe): usar :func:`element_text`.
- O texto logo depois de uma tag fechada (``<b>Baixa:</b> 01/01/2020``) fica em
  ``elem.tail``, e ``drop_tree()`` e ``parent.remove(elem)`` o apagam junto: usar
  :func:`remover_elemento`. Em ``fragments_fromstring``, o ``tail`` de cada fragmento
  também conta.
- ``"\x00"`` em ``.text`` levanta ``ValueError`` (controle XML): para marcador
  temporário, usar um caractere da área de uso privado, como ``"\ue000"``.
- ``node.cssselect(...)`` recompila o seletor a cada chamada e casa o próprio nó:
  usar :func:`css_select` e :func:`css_first`, que compilam uma vez.

Limites da ``libxml2`` (medidos em 14/12/2026, ``lxml`` 6.2.1 com ``libxml2`` 2.14.6,
em 340 samples HTML): aninhamento de 256 níveis (maior real, 34), nó de texto ou
atributo de 10 MB (maior real, 57 KB) e resposta mais pesada de 1,6 MB (``cjsg`` do STM).
O ``huge_tree=True`` fica desligado: não protege nada que importe e esconde o corte
(a profundidade segue limitada, em 2.048 níveis, e o nó de texto sobe a 1 GB); nenhum
dos dois modos limita o documento inteiro, e a árvore ocupa de 8 a 10 vezes o HTML
(100 MB de HTML levam de 0,5 a 0,9 GB), o que só :data:`LIMITE_DO_HTML` segura. O
``requests`` lê o corpo inteiro antes de qualquer conferência, então o corpo recusado
ocupa memória uma vez; limitar no HTTP pediria ``stream=True`` em todo pedido.

Versões da ``libxml2``: as wheels de Linux e macOS do ``lxml`` 6.x trazem a 2.14; as de
Windows, a 2.11.9; o ``lxml`` compilado, o pacote da distribuição e o do conda usam a do
sistema (2.12, 2.13). Onde a diferença muda o dado dos raspadores, a leitura as iguala:

- o trecho da contagem do STM termina no fim de uma tag (``stm/download.py::_no_trecho``):
  cortado no meio de um atributo, a 2.11 e a 2.12 registram um ``ERR_NO_MEMORY`` com nível
  ``FATAL`` falso e a leitura recusaria a página;
- ``&nbsp`` sem ponto e vírgula: a 2.14 o decodifica, as anteriores o deixam no texto (o
  nome do advogado do ``cposg`` do TJSP saía ``&nbsp Fulano``); :func:`_ler` põe o ponto
  e vírgula antes do parse;
- a regra de recusa é o nível ``FATAL`` ou o tipo ``ERR_NO_MEMORY``: da 2.13 em diante todo
  limite registra ``FATAL``; a 2.11 e a 2.12 registram ``ERR_NO_MEMORY`` sem ``FATAL`` no nó
  de texto e no script acima de 10 MB (o ``lxml`` anterior ao 6.0.2 nem nomeia o
  ``ERR_RESOURCE_LIMIT``, mas o nível é ``FATAL``).

Diferenças que ficam sem igualar, por não mudarem dado testado: a 2.14 normaliza ``\r\n``
para ``\n`` (109 samples, 16 tribunais), lê a referência numérica da faixa 128 a 159
(``&#150;``) como o caractere do windows-1252 e não como controle, deixa o texto solto
direto no ``<body>`` (as anteriores o põem num ``<p>``) e mantém o nome inteiro de atributo
malformado. Coletas feitas com versões diferentes podem mostrar essas diferenças no texto.
Na 2.11, o atributo de mais de 10 MB corta o resto do documento sem registrar erro (nenhum
portal chega perto). A resposta cortada dentro de um atributo é recusada na 2.11 e na 2.12
e lida sem erro da 2.13 em diante.
"""
from __future__ import annotations

import functools
import html
import json
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from importlib import import_module
from typing import TYPE_CHECKING, Any, TypeVar, cast

from juscraper.common.avisos import avisar
from juscraper.common.sob_demanda import lxml_etree, lxml_html, tipos_carregados
from juscraper.common.texto import traduzir_c1_cp1252_utf8
from juscraper.core.exceptions import HtmlForaDosLimitesError

if TYPE_CHECKING:
    from cssselect import HTMLTranslator

    HtmlElement = lxml_html.HtmlElement
else:

    class _MetaHtmlElement(type):
        """Permite ``isinstance(x, HtmlElement)`` sem carregar o ``lxml`` enquanto nenhum nó foi criado."""

        def __instancecheck__(cls, instance: object) -> bool:
            return isinstance(instance, tipos_carregados("lxml.html", "HtmlElement"))

        def __subclasscheck__(cls, subclass: type) -> bool:
            return issubclass(subclass, tipos_carregados("lxml.html", "HtmlElement"))

    class HtmlElement(metaclass=_MetaHtmlElement):
        """Tipo de nó HTML (``lxml.html.HtmlElement``) para anotações e ``isinstance`` sem carregar o ``lxml``."""


@functools.cache
def _tradutor_css() -> HTMLTranslator:
    """Instancia ``cssselect.HTMLTranslator`` sob demanda, na primeira compilação de seletor CSS."""
    return cast("HTMLTranslator", import_module("cssselect").HTMLTranslator())


@functools.cache
def _classes_dos_nos() -> lxml_etree.ElementDefaultClassLookup:
    """Lookup de classes dos nós HTML sem as classes de formulário (``InputElement``, ``FormElement``)."""
    return lxml_etree.ElementDefaultClassLookup(
        element=lxml_html.HtmlElement,
        comment=lxml_html.HtmlComment,
        pi=lxml_html.HtmlProcessingInstruction,
        entity=lxml_html.HtmlEntity,
    )

_MB = 1024 * 1024

LIMITE_DO_HTML = 50 * _MB
"""Maior HTML, em bytes, que :func:`parse_html` e :func:`fragmentos_html` leem.

Nenhum limite da ``libxml2`` cobre o documento inteiro, e a árvore ocupa
várias vezes o HTML; o valor sai da maior página real medida (cerca de 30 vezes
menor), com folga para páginas maiores (processo com milhares de movimentações,
``resultados_por_pagina`` maior). É conferido sobre ``len(origem)`` antes de decodificar
e de novo nos bytes UTF-8 que o parser recebe.
"""

# A mais antiga medida: a das wheels de Windows do lxml (2.11.9). As de Linux e
# macOS trazem a 2.14, e o lxml compilado sobre a libxml2 do sistema (distribuição
# Linux, conda) pode trazer outra (ver o docstring do módulo).
_LIBXML2_MINIMA = (2, 11, 0)

# ``&nbsp`` sem ponto e vírgula (o TJSP o põe antes do nome do advogado): a
# libxml2 2.14 o decodifica, e as anteriores o deixam no texto. Seguido de
# letra, dígito ou ``=``, fica como está: a 2.14 o decodifica no texto, mas não
# no atributo (``?a=1&nbspx=2``), e só o parser sabe qual dos dois é.
_NBSP_SEM_PONTO_E_VIRGULA = re.compile(r"&nbsp(?![;A-Za-z0-9=])")

_T = TypeVar("_T")


@functools.cache
def _avisar_libxml2_antiga() -> None:
    """Avisa, na primeira leitura, que a ``libxml2`` é anterior a ``_LIBXML2_MINIMA``, a mais antiga medida."""
    versao = lxml_etree.LIBXML_VERSION
    if versao >= _LIBXML2_MINIMA:
        return
    avisar(
        f"O lxml instalado usa a libxml2 {'.'.join(map(str, versao))}, anterior à "
        f"{'.'.join(map(str, _LIBXML2_MINIMA[:2]))}, a mais "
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
    :data:`LIMITE_DO_HTML` (ver o docstring do módulo).

    Raises:
        HtmlForaDosLimitesError: ``origem`` passa de :data:`LIMITE_DO_HTML`,
            ou a ``libxml2`` parou de ler antes do fim (aninhamento além de
            256 níveis, nó de texto ou atributo com mais de 10 MB).
    """
    if isinstance(origem, HtmlElement):
        return origem
    return _ler(origem, lxml_html.document_fromstring, lambda: lxml_html.Element("html"))


def fragmentos_html(origem: str | bytes) -> list[str | HtmlElement]:
    """Lê ``origem`` como fragmentos (texto solto e elementos), com os limites de :func:`parse_html`.

    É o ``lxml.html.fragments_fromstring`` para a resposta que não é página,
    como a ementa completa do TJPR: devolve ``[]`` para ``origem`` vazia.

    Raises:
        HtmlForaDosLimitesError: Nos mesmos casos de :func:`parse_html`.
    """
    return _ler(origem, lxml_html.fragments_fromstring, list)


def _ler(origem: str | bytes, ler: Callable[..., _T], vazio: Callable[[], _T]) -> _T:
    """Prepara ``origem``, lê com ``ler`` e confere que a ``libxml2`` leu até o fim.

    O tamanho é conferido antes de decodificar, para não copiar o texto
    recusado, e de novo nos bytes UTF-8 que o parser recebe, que crescem com
    acentos (``str``) e com a conversão de latin-1. Com ``recover=True``, a
    ``libxml2`` que para num limite não levanta: devolve o que leu até ali
    (ou nada, com ``ParserError``), e só o ``error_log`` registra a parada.
    A parada é um erro ``FATAL`` ou ``ERR_NO_MEMORY``, e o ``&nbsp`` sem ponto e
    vírgula o ganha antes do parse; o motivo de cada um, por versão da
    ``libxml2``, está no docstring do módulo.
    """
    _avisar_libxml2_antiga()
    _exigir_tamanho(len(origem))
    texto = decodificar_html(origem)
    if "\x00" in texto:
        texto = texto.replace("\x00", "")
    # Só a página com ``&nbsp`` sem ponto e vírgula passa pela regex; o eSAJ
    # traz milhares de ``&nbsp;`` por página.
    if texto.count("&nbsp") != texto.count("&nbsp;"):
        texto = _NBSP_SEM_PONTO_E_VIRGULA.sub("&nbsp;", texto)
    # ``\x85`` (NEL) conta como espaço antes de virar ``…`` em :func:`traduzir_c1_cp1252_utf8`.
    if not texto or (texto.isspace() and "\x85" not in texto):
        return vazio()
    # O controle C1 é o caractere do windows-1252 que o portal declarou latin-1 (o navegador o lê assim). Aqui, antes
    # de qualquer ``split`` do parser, que comeria o ``\x85`` ("…") como espaço.
    dados = traduzir_c1_cp1252_utf8(texto.encode("utf-8"))
    _exigir_tamanho(len(dados))
    parser = lxml_html.HTMLParser(encoding="utf-8", remove_comments=True, recover=True)
    parser.set_element_class_lookup(_classes_dos_nos())
    try:
        lido = ler(dados, parser=parser)
    except lxml_etree.ParserError:
        lido = vazio()
    for erro in parser.error_log:
        if erro.level == lxml_etree.ErrorLevels.FATAL or erro.type == lxml_etree.ErrorTypes.ERR_NO_MEMORY:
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


# O seletor só de id ou de classe, com ou sem a tag: ``#id``, ``.classe``, ``div.classe``.
_CSS_SIMPLES = re.compile(r"([a-zA-Z][a-zA-Z0-9]*)?([#.])([a-zA-Z_][a-zA-Z0-9_-]*)")


def _xpath_do_css(seletor: str) -> str:
    """O XPath descendente de um seletor CSS.

    O seletor simples (:data:`_CSS_SIMPLES`) parte do atributo e volta ao elemento, em vez de avaliar uma
    condição em cada elemento, como faz o XPath do ``cssselect``: acha os mesmos nós, na mesma ordem, e na
    página inteira custa de 1/2 a 1/5 do tempo (medido em 25/12/2026).
    """
    simples = _CSS_SIMPLES.fullmatch(seletor)
    if simples is None:
        return _tradutor_css().css_to_xpath(seletor, prefix="descendant::")
    tag, tipo, nome = simples.groups()
    elemento = f"descendant::{tag.lower() if tag else '*'}"
    if tipo == "#":
        return f"{elemento}/@id[. = '{nome}']/.."
    # O primeiro ``contains``, barato, poupa o segundo de quase todos os nós.
    return f"{elemento}/@class[contains(., '{nome}')][contains(concat(' ', normalize-space(.), ' '), ' {nome} ')]/.."


@functools.lru_cache(maxsize=1024)
def _compilar_css(seletor: str) -> lxml_etree.XPath:
    """Compila um seletor CSS em XPath descendente (mesma semântica de ``Tag.select``)."""
    return lxml_etree.XPath(_xpath_do_css(seletor))


@functools.lru_cache(maxsize=1024)
def _compilar_css_primeiro(seletor: str) -> lxml_etree.XPath:
    """Compila um seletor CSS para o primeiro descendente, sem materializar a lista inteira."""
    return lxml_etree.XPath(f"({_xpath_do_css(seletor)})[1]")


def css_select(node: HtmlElement, seletor: str) -> list[HtmlElement]:
    """Todos os descendentes de ``node`` que casam com ``seletor`` CSS."""
    return cast("list[HtmlElement]", _compilar_css(seletor)(node))


def css_first(node: HtmlElement, seletor: str) -> HtmlElement | None:
    """Primeiro descendente de ``node`` que casa com ``seletor`` CSS, ou ``None``."""
    achados = cast("list[HtmlElement]", _compilar_css_primeiro(seletor)(node))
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


# Os nós de texto como ``str`` comum, na ordem da página, sem criar em Python o elemento de cada um (o
# ``itertext`` cria); medido em 25/12/2026, metade do tempo dele nas linhas do eSAJ.
_TEXTOS = etree.XPath("descendant::text()", smart_strings=False)


def _juntar_textos(textos: Iterable[str], separator: str, *, strip: bool) -> str:
    if strip:
        # Lista, e não gerador: o ``join`` monta a lista de qualquer jeito.
        return separator.join([parte for texto in textos if (parte := texto.strip())])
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
    return _juntar_textos(cast("list[str]", _TEXTOS(node)), separator, strip=strip)


def element_classes(node: HtmlElement) -> list[str]:
    """Lista de classes CSS de ``node`` (vazia sem atributo ``class``)."""
    return (node.get("class") or "").split()


def html_para_str(node: HtmlElement, *, with_tail: bool = True) -> str:
    """Serializa ``node`` em HTML unicode, adiando o import de ``lxml.html``."""
    return lxml_html.tostring(node, encoding="unicode", with_tail=with_tail)


def inner_html(node: HtmlElement) -> str:
    """HTML interno dos filhos de ``node``, equivalente a ``Tag.decode_contents()``.

    O texto antes do primeiro filho (``node.text``) vem decodificado do lxml e
    é escapado aqui, como o ``tostring`` escapa o dos filhos e o ``tail``.
    """
    partes: list[str] = [html.escape(node.text, quote=False)] if node.text else []
    partes.extend(lxml_html.tostring(filho, encoding="unicode") for filho in node)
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


def anexar_json(pagina: str, id_do_script: str, valores: Mapping[str, object]) -> str:
    """``pagina`` com ``valores`` num ``script`` no fim, que :func:`ler_json_anexado` lê.

    Guarda na própria página o que o download obteve fora dela: a página
    continua uma string, e a retomada grava a tabela já completa.
    """
    # ``<\/`` mantém o JSON válido e impede que um texto com ``</script>`` feche o elemento.
    dados = json.dumps(valores, ensure_ascii=False).replace("</", "<\\/")
    return f'{pagina}<script type="application/json" id="{id_do_script}">{dados}</script>'


def ler_json_anexado(pagina: str, id_do_script: str) -> dict[str, Any] | None:
    """O que :func:`anexar_json` pôs em ``pagina``, de um ou mais ``script``; ``None`` sem nenhum."""
    # Lido no texto, e não no HTML montado, que descarta o que vem depois do ``</html>``.
    padrao = rf'<script type="application/json" id="{re.escape(id_do_script)}">(.*?)</script>'
    scripts = re.findall(padrao, pagina, re.DOTALL)
    if not scripts:
        return None
    return {chave: valor for script in scripts for chave, valor in json.loads(script).items()}
