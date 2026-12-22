"""Contagem de resultados e de páginas na resposta do portal.

HTML: cascata de seletores CSS e, no texto achado, cascata de regex
(:func:`extract_count_with_cascade`, refs #87), porque o markup dos tribunais
muda sem aviso. JSON: o valor num caminho fixo (:func:`contagem_json`,
:class:`RespostaJson`). Nos dois, a contagem ausente levanta em
:func:`resolve_total_pages`, em vez de virar busca vazia.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Generic, NamedTuple, TypeVar

import lxml.html

from ...core.exceptions import PaginaInesperadaError
from ...core.html import HtmlElement, css_select, element_text, parse_html

_NUMERO_PAGINA_RE = re.compile(r"[0-9]+")


def _coerce_int(raw: str) -> int | None:
    digits = raw.replace(".", "").replace(",", "")
    return int(digits) if digits.isdigit() else None


def _extract_from_match(match: re.Match[str]) -> int | None:
    for group in match.groups():
        if group is None:
            continue
        coerced = _coerce_int(group)
        if coerced is not None:
            return coerced
    return _coerce_int(match.group(0))


def _elementos_do_seletor(doc: HtmlElement, seletor: str) -> list[HtmlElement]:
    """Descendentes de ``doc`` que casam ``seletor``, incluindo ancestrais fora de ``doc`` como ``Tag.select``."""
    achados = css_select(doc, seletor)
    if achados or doc.getparent() is None:
        return achados
    raiz = doc.getroottree().getroot()
    if raiz is doc:
        return []
    descendentes = set(doc.iter())
    descendentes.discard(doc)
    return [el for el in css_select(raiz, seletor) if el in descendentes]


class AvisoVazio(NamedTuple):
    """Aviso de busca vazia: os marcadores só valem no texto dos ``seletores``.

    Ementas e sentenças citam as frases do aviso ("nenhum documento
    encontrado nos autos"), e por isso o texto da página inteira não serve:
    o marcador é procurado só nos elementos que o portal usa para o aviso
    (``div.alert-danger`` no STM, por exemplo). Fora da contagem, o caller
    usa :meth:`presente` para checar o aviso, em vez de procurar os
    marcadores no HTML.

    Attributes:
        seletores: Seletores CSS do contêiner do aviso.
        marcadores: Substrings (sem diferença de maiúsculas) procuradas no
            texto de cada elemento que os seletores casam.
    """

    seletores: tuple[str, ...]
    marcadores: tuple[str, ...]

    def presente(self, html: str | HtmlElement) -> bool:
        """Diz se algum marcador aparece no texto de algum elemento dos seletores.

        Args:
            html: HTML bruto ou trecho já parseado (``HtmlElement``).
                Com um nó já parseado, os seletores casam os descendentes dele.
        """
        marcadores = [marcador.lower() for marcador in self.marcadores]
        doc = parse_html(html)
        textos = (
            element_text(elemento, " ", strip=True).lower()
            for seletor in self.seletores
            for elemento in _elementos_do_seletor(doc, seletor)
        )
        return any(marcador in texto for texto in textos for marcador in marcadores)


def _html_bruto(html: str | HtmlElement) -> str:
    if isinstance(html, str):
        return html
    return lxml.html.tostring(html, encoding="unicode")


def _collect_candidates(
    doc: HtmlElement,
    html: str | HtmlElement,
    css_selectors: Sequence[str],
    *,
    fallback_html: bool,
) -> list[str]:
    candidates = [
        content
        for selector in css_selectors
        for element in _elementos_do_seletor(doc, selector)
        if (content := element_text(element, " ", strip=True))
    ]
    # Serializar a árvore inteira custa caro: só quando o HTML bruto é usado.
    return candidates or ([_html_bruto(html)] if fallback_html else [])


def _extract_first(
    candidates: Sequence[str],
    regex_patterns: Sequence[re.Pattern[str]],
) -> int | None:
    for candidate in candidates:
        for pattern in regex_patterns:
            match = pattern.search(candidate)
            if not match:
                continue
            value = _extract_from_match(match)
            if value is not None:
                return value
    return None


def extract_count_with_cascade(
    html: str | HtmlElement,
    *,
    css_selectors: Sequence[str] = (),
    regex_patterns: Sequence[re.Pattern[str]] = (),
    aviso_vazio: AvisoVazio | None = None,
    fallback_html: bool = False,
) -> int | None:
    r"""Extrai uma contagem (resultados ou paginas) usando cascata.

    O retorno ``None`` quer dizer markup não reconhecido. O caller deve
    passá-lo a :func:`resolve_total_pages` ou levantar: assumir 1 página ou
    0 resultados faz o download parar na primeira página sem aviso.

    A ordem é: seletores e regex; ``aviso_vazio``; ``None``. O aviso de busca
    vazia só vale quando nenhuma contagem foi achada, e só dentro dos
    seletores dele, porque ementas e sentenças citam essas frases ("nenhum
    documento encontrado nos autos") e uma contagem 0 faz o download parar na
    primeira página sem aviso.

    Args:
        html: HTML bruto da primeira pagina de resultados, ou o trecho ja
            parseado (``HtmlElement``) onde a contagem esta, como o ``div`` de uma
            tabela, sem parsear de novo. Com um ``HtmlElement``, a
            cascata inteira (seletores, regex, ``fallback_html`` e
            ``aviso_vazio``) olha so o trecho.
        css_selectors: Seletores CSS tentados em ordem. Para cada um,
            ``soup.select(selector)`` produz elementos cujo texto vira
            candidato. Se nenhum seletor casa elemento com texto (ou se a
            lista e vazia), a cascata nao acha contagem, salvo com
            ``fallback_html=True``.
        regex_patterns: Regex tentadas em ordem para cada texto candidato.
            Se a regex tem grupos, retorna o primeiro grupo numerico
            valido; caso contrario tenta ``group(0)``. Vence o primeiro
            match valido na ordem da cascata (candidato, depois regex).
        aviso_vazio: Contêiner e frases do aviso de busca vazia
            (:class:`AvisoVazio`), consultado quando a cascata nao acha
            contagem; se algum marcador aparece no texto de algum elemento
            dos seletores do aviso, o util retorna ``0``. Fora desses
            elementos o marcador nao conta. Com um ``HtmlElement``, os seletores
            casam os descendentes dela, como ``css_selectors``.
        fallback_html: Se ``True``, as regex rodam no HTML bruto quando
            nenhum seletor casa elemento com texto. Default ``False``: o
            HTML inteiro traz as ementas, e uma regex como ``de\\s+(\\d+)\\)``
            casa "(fevereiro de 2009)" nelas. So quando todas as regex exigem
            as palavras do rotulo do resumo ("Documentos encontrados: N"),
            que tambem nao podem casar com o aviso de busca vazia, porque a
            regex roda antes de ``aviso_vazio``.

    Returns:
        ``int`` extraido; ``0`` quando a cascata nao acha contagem e o
            ``aviso_vazio`` aparece; ``None`` nos demais casos.
    """
    if isinstance(html, str) and not css_selectors and aviso_vazio is None:
        # Só regex no HTML bruto: parsear a página (de quase 1 MB no TJSC) não serviria a nada.
        return _extract_first([html] if fallback_html else [], regex_patterns)
    doc = html if isinstance(html, HtmlElement) else parse_html(html)
    candidates = _collect_candidates(doc, html, css_selectors, fallback_html=fallback_html)
    value = _extract_first(candidates, regex_patterns)
    if value is not None:
        return value
    if aviso_vazio is not None and aviso_vazio.presente(doc):
        return 0
    return None


def parse_page_number(valor: str, *, tribunal: str, origem: str) -> int:
    """Converte o número de página lido de um link; exige dígitos ASCII e valor >= 1.

    Só ``[0-9]``: ``str.isdigit`` aceita ``²``, que ``int()`` recusa com uma
    mensagem que não diz de onde veio, e ``str.isdecimal`` aceita dígitos de
    largura total, que nenhum portal gera. ``0`` passaria no teste de dígito
    e viraria total 0, e o download pararia na primeira página sem erro.

    Raises:
        ValueError: Quando ``valor`` não é inteiro >= 1 em dígitos ASCII.
    """
    if not _NUMERO_PAGINA_RE.fullmatch(valor) or int(valor) < 1:
        raise ValueError(f"{tribunal}: {origem} sem número de página válido (inteiro >= 1): {valor!r}")
    return int(valor)


def contagem_json(dados: object, *caminho: str | int) -> int | None:
    """A contagem no ``caminho`` de uma resposta JSON, ou ``None`` quando ela falta ou não é inteiro >= 0.

    Para o portal JSON que informa o total da busca: o ``None`` vai para
    :func:`resolve_total_pages`, que levanta. ``.get("total", 0)`` e ``or 0``
    leem a resposta de erro, que não traz a chave, como busca vazia, e o
    download para na primeira página sem aviso. É a regra do
    ``contagem_da_resposta`` do DataJud, que continua com contrato próprio
    (``TypeError`` e ``relation``).

    Args:
        dados: Resposta JSON já decodificada.
        caminho: Chaves de objeto (``str``) e índices de lista (``int`` >= 0)
            até a contagem, como ``("hits", "total", "value")``.

    Returns:
        O inteiro no caminho; ``None`` quando alguma chave falta, quando um
            passo não é objeto ou lista, ou quando o valor não é inteiro >= 0.
            ``bool`` (que herda de ``int``), ``float`` e texto com dígitos não
            contam: quem precisa converter faz isso no tribunal, com o formato
            medido.
    """
    valor = _no_caminho(dados, caminho)
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:  # ``bool`` herda de ``int``
        return None
    return valor


def paginas_declaradas_json(dados: object, *caminho: str | int) -> list[int]:
    """O total de páginas que a resposta JSON declara, para ``totais_links`` de :func:`resolve_total_pages`.

    O portal que informa o total de resultados e o de páginas (``total`` e
    ``total_pages``) tem o total de páginas calculado pela contagem e
    conferido com o dele: se o portal cortar o tamanho de página pedido, a
    divergência levanta, em vez de o download parar antes do fim. Vazio sem a
    chave ou com ``0``, o da busca vazia, que dá 1 página.
    """
    declarado = contagem_json(dados, *caminho)
    return [declarado] if declarado else []


def itens_json(dados: object, *caminho: str | int) -> list | None:
    """A lista de itens no ``caminho`` de uma resposta JSON, ou ``None`` quando ela falta ou não é lista.

    Para o gancho ``itens_da_pagina`` de :func:`baixar_paginas_pedidas` no
    portal JSON: a resposta de erro, sem a lista, conta ``None`` e levanta,
    em vez de virar página vazia por ``.get("docs", [])``. O caminho segue as
    regras de :func:`contagem_json`.
    """
    valor = _no_caminho(dados, caminho)
    return valor if isinstance(valor, list) else None


@dataclass(frozen=True)
class RespostaJson:
    """Onde a resposta JSON de um portal traz a contagem e os itens: os ganchos de :func:`baixar_paginas_pedidas`.

    Declarada uma vez no módulo do tribunal, como :class:`PaginaEsperada`
    (``_RESPOSTA = RespostaJson(("hits", "total"), ("hits", "hits"), "_id")``),
    para que contagem, itens e chaves saiam dos mesmos caminhos no total de
    páginas e na conferência de cada página::

        baixar_paginas_pedidas(
            paginas, buscar, partial(_RESPOSTA.contagem, resultados_por_pagina=10, tribunal="TJXX"),
            OpcoesDoLaco(
                tribunal="TJXX", ler_parcial=ler, sleep_time=0.5, itens_da_pagina=_RESPOSTA.itens_da_pagina,
            ),
        )

    Attributes:
        total: Caminho da contagem de resultados (:func:`contagem_json`).
        itens: Caminho da lista de itens (:func:`itens_json`).
        chave: Campo do identificador de cada item (lido com ``.get``) ou a
            função que o calcula.
    """

    total: tuple[str | int, ...]
    itens: tuple[str | int, ...]
    chave: str | Callable[[Any], Hashable]

    def n_resultados(self, dados: object) -> int | None:
        """A contagem de resultados; ``None`` sem ela."""
        return contagem_json(dados, *self.total)

    def lista(self, dados: object) -> list | None:
        """A lista de itens; ``None`` sem ela."""
        return itens_json(dados, *self.itens)

    def tem_lista(self, dados: object) -> bool:
        """Se a resposta traz a lista de itens, mesmo vazia: o ``reconhece`` da :class:`PaginaEsperada` do portal."""
        return self.lista(dados) is not None

    def n_itens(self, dados: object) -> int | None:
        """Quantos itens tem a página; ``None`` sem a lista."""
        itens = self.lista(dados)
        return None if itens is None else len(itens)

    def chave_de(self, item: dict) -> Hashable:
        """O identificador de um item."""
        return self.chave(item) if callable(self.chave) else item.get(self.chave)

    def itens_da_pagina(self, dados: object) -> tuple[int, list[Hashable]] | None:
        """Quantos itens tem a página e o identificador de cada um, numa leitura só; ``None`` sem a lista.

        É o gancho ``itens_da_pagina`` de :func:`baixar_paginas_pedidas`.
        """
        itens = self.lista(dados)
        return None if itens is None else (len(itens), [self.chave_de(item) for item in itens])

    def contagem(
        self, dados: object, *, resultados_por_pagina: int, tribunal: str, totais_links: Iterable[int] = ()
    ) -> Contagem[int]:
        """Os totais da busca pela contagem, conferida com os itens da página (:func:`contagem_pelos_resultados`)."""
        return contagem_pelos_resultados(
            self.n_resultados(dados),
            resultados_por_pagina=resultados_por_pagina,
            totais_links=totais_links,
            tribunal=tribunal,
            n_linhas=self.n_itens(dados),
        )


_SEM_VALOR = object()


def _no_caminho(dados: object, caminho: tuple[str | int, ...]) -> object:
    """O valor no ``caminho`` de :func:`contagem_json`, ou ``_SEM_VALOR`` quando ele não leva a nada."""
    valor: Any = dados
    for passo in caminho:
        if isinstance(passo, int) and passo < 0:
            return _SEM_VALOR
        try:
            valor = valor[passo]
        except (KeyError, IndexError, TypeError):
            return _SEM_VALOR
    return valor


def resolve_total_pages(
    n_resultados: int | None,
    *,
    resultados_por_pagina: int,
    totais_links: Iterable[int] = (),
    tribunal: str,
    n_linhas: int | None = None,
) -> int:
    """Calcula o total de páginas pela contagem de resultados e confere com os links.

    A contagem publicada na página (``N registros encontrados``) é a fonte do
    total, e não o link de última página: o link some ou muda de contêiner
    quando o tribunal troca o tema do paginador, e o maior número visível sem
    ele é o fim da janela de páginas, não o total. ``totais_links`` traz o
    que os links de última página apontam (1 para link desativado); cada
    valor precisa bater com a conta, e qualquer divergência (link com
    ``page=1`` numa busca de várias páginas, "Última" desativada com "Próxima"
    ativa, tamanho de página errado no payload) levanta em vez de escolher um
    lado. Zero resultados dá 1 página: o caller já tem a primeira.

    ``n_linhas`` são os resultados da página em que a contagem foi lida. Mais
    linhas que a contagem (contagem 0 numa página com resultados, ou contagem
    de outra busca) levanta: a contagem não é desta página. Linhas a menos
    não levantam aqui, porque a página lida pode estar além do total; a
    página dentro do total sem itens é conferida por :class:`ConferenciaDePaginas`.

    Raises:
        PaginaInesperadaError: Quando ``n_resultados`` é ``None`` (a página
            não traz a contagem, por exemplo página de erro ou markup novo),
            quando algum link aponta para total diferente do calculado ou
            quando ``n_linhas`` passa de ``n_resultados``. Herda de
            ``ValueError``, o erro levantado antes dela.
    """
    return contagem_pelos_resultados(
        n_resultados,
        resultados_por_pagina=resultados_por_pagina,
        totais_links=totais_links,
        tribunal=tribunal,
        n_linhas=n_linhas,
    ).n_pags


def exigir_pagina_cheia(
    n_pags: int, n_linhas: int | None, *, resultados_por_pagina: int, tribunal: str, url: str | None = None
) -> None:
    """Levanta se a primeira página de uma busca de várias páginas não traz ``resultados_por_pagina`` linhas.

    Confere o tamanho de página com que o raspador divide a contagem
    (:func:`resolve_total_pages`): com outro tamanho, a conta pede páginas
    vazias ou perde resultados, sem erro. Só a página 1 tem de vir cheia; a
    busca de página única não é conferida. Quem confere as páginas com
    :class:`ConferenciaDePaginas` passa a ela ``resultados_por_pagina``, e ela
    chama esta função na página 1 (o laço comum o faz pela :class:`Contagem`);
    a chamada direta é para quem não confere a página 1 com ela (regra em
    ``docs/_dev/contagem-e-conferencia.md`` > **Conferência de cada resposta**).

    Args:
        n_pags: Total de páginas da busca.
        n_linhas: Linhas da primeira página; ``None`` quando ela não é página
            de resultados.
        resultados_por_pagina: O tamanho de página usado na conta do total.
        tribunal: Sigla do tribunal, que abre a mensagem.
        url: Endereço da primeira página, para a mensagem e o erro.

    Raises:
        PaginaInesperadaError: Quando ``n_pags > 1`` e ``n_linhas`` não é
            ``resultados_por_pagina``.
    """
    if n_pags <= 1 or n_linhas == resultados_por_pagina:
        return
    linhas = "não é página de resultados" if n_linhas is None else f"traz {n_linhas} linha(s)"
    origem = f" ({url})" if url else ""
    raise PaginaInesperadaError(
        f"{tribunal}: a busca tem {n_pags} páginas de {resultados_por_pagina}, mas a primeira{origem} {linhas}; "
        "o portal mudou o tamanho da página ou a página veio incompleta.",
        tribunal=tribunal,
        etapa="contagem",
        pagina=1,
        url=url,
    )


if TYPE_CHECKING:
    # ``default`` (PEP 696) só chega ao ``typing`` no 3.13: o mypy o lê nos stubs de ``typing_extensions``, sem
    # depender do pacote em tempo de execução. Com ele, ``Contagem`` sem parâmetro é ``Contagem[int | None]``.
    from typing_extensions import TypeVar as _TypeVarComDefault

    _N_co = _TypeVarComDefault("_N_co", bound=int | None, covariant=True, default=int | None)
else:
    _N_co = TypeVar("_N_co", bound=int | None, covariant=True)


@dataclass(frozen=True, kw_only=True, slots=True)
class Contagem(Generic[_N_co]):
    """Os totais de uma busca, lidos na resposta da primeira requisição: o que :func:`baixar_paginas_pedidas` recebe.

    Os dois saem de uma leitura só da página; com o total de resultados, o de
    páginas sai de :func:`contagem_pelos_resultados`, que devolve
    ``Contagem[int]``: o mypy sabe que ``n_resultados`` não é ``None``, e quem
    a usa não precisa de ``cast``. O parâmetro de tipo só existe para o mypy;
    em tempo de execução, é a mesma classe.

    Attributes:
        n_pags: Total de páginas, que corta a seleção.
        n_resultados: Total de resultados, para a conferência
            (:class:`ConferenciaDePaginas`): com ele, também a página 1 de uma
            busca de página única com resultados tem de trazer item. ``None``
            só quando o portal não o publica, com o motivo num comentário no
            raspador e em ``EXCECOES_N_RESULTADOS`` do gate.
        resultados_por_pagina: O tamanho de página com que ``n_pags`` foi
            calculado. Com ele, a página 1 de uma busca de várias páginas tem
            de vir cheia (:func:`exigir_pagina_cheia`, pela
            :class:`ConferenciaDePaginas` do laço). ``None`` quando o total de
            páginas não sai de uma divisão, como no TJRR.
    """

    n_pags: int
    n_resultados: _N_co
    resultados_por_pagina: int | None = None


def contagem_pelos_resultados(
    n_resultados: int | None,
    *,
    resultados_por_pagina: int,
    tribunal: str,
    totais_links: Iterable[int] = (),
    n_linhas: int | None = None,
) -> Contagem[int]:
    """A :class:`Contagem` pelo total de resultados, com o de páginas calculado e conferido.

    Os argumentos, as regras e os erros estão em :func:`resolve_total_pages`,
    que devolve só o total de páginas desta função.
    """
    if n_resultados is None:
        raise PaginaInesperadaError(
            f"{tribunal}: a página lida não traz a contagem de resultados; "
            "o total de páginas não pode ser determinado sem estimar.",
            tribunal=tribunal,
            etapa="contagem",
        )
    if n_linhas is not None and n_linhas > n_resultados:
        raise PaginaInesperadaError(
            f"{tribunal}: a página lida traz {n_linhas} resultado(s), mas a contagem diz {n_resultados}; "
            "a contagem não é a desta página.",
            tribunal=tribunal,
            etapa="contagem",
        )
    n_pags = max(1, math.ceil(n_resultados / resultados_por_pagina))
    divergentes = sorted(set(totais_links) - {n_pags})
    if divergentes:
        raise PaginaInesperadaError(
            f"{tribunal}: o link de última página aponta {divergentes}, mas {n_resultados} resultados "
            f"em páginas de {resultados_por_pagina} dão {n_pags} página(s).",
            tribunal=tribunal,
            etapa="contagem",
        )
    return Contagem(n_pags=n_pags, n_resultados=n_resultados, resultados_por_pagina=resultados_por_pagina)
