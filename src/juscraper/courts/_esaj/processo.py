"""A página do processo e as de movimentações do eSAJ, conferidas antes de lidas ou gravadas.

O ``show.do``, a busca que cai direto no processo e o
``carregarMovimentacoesAjax.do`` respondem 200 também com a página de erro
("Não foi possível executar esta operação"), o formulário de busca e a sessão
expirada. Lida ou gravada, essa página daria processo sem partes nem
movimentações. As conferências daqui servem ao cpopg do eSAJ, ao cposg e ao
acórdão por processo (TJAC, TJAL, TJAM e TJSP), e levantam ``PaginaInesperadaError``
(:func:`~juscraper.utils.pagination.exigir_pagina`). A página do tipo certo
cuja marcação o código não lê (listagem sem processo, link sem código) levanta
:class:`MarcacaoInesperadaError`: o cpopg e o cposg refazem a busca na
primeira, que pode passar, e não na segunda, que daria o mesmo resultado.

O fluxo da consulta de 2º grau (``search.do``, modal ou listagem, ``show.do``
de cada processo e ``carregarMovimentacoesAjax.do``) também fica aqui, em
:func:`buscar_processos`, :func:`abrir_processo` e :func:`paginas_movimentacoes`:
o cposg e o acórdão por processo o seguem do mesmo jeito. O acórdão junta os
dois primeiros em :func:`processos_da_busca`; o cposg os chama um a um, para
não reabrir numa nova tentativa a página que já veio.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Callable, Iterable, Iterator
from datetime import date
from typing import TYPE_CHECKING, Literal, NamedTuple
from urllib.parse import parse_qs, urlparse

from ...common.caminhos import safe_path_component
from ...common.cnj import format_cnj, split_cnj
from ...common.datas import ler_data_br
from ...core.exceptions import PaginaInesperadaError
from ...core.html import HtmlElement, css_first, css_select, element_text, inner_html, parse_html
from ...utils.pagination import PaginaEsperada, exigir_pagina
from .secoes import julgamentos_do_processo

if TYPE_CHECKING:
    import requests

SINAL_NAO_ENCONTRADO = "a consulta pública não mostra o número, que pode não existir ou estar em segredo de justiça"
"""Sinal do ``nao_encontrado`` no aviso agregado, para ``sinal_nao_encontrado`` de ``avisar_falhas``.

O eSAJ responde igual ao número inexistente e ao processo em segredo de
justiça, que a consulta pública não mostra. Serve ao cpopg do eSAJ, ao cposg
e ao acórdão por processo.
"""

_SEM_INFORMACOES = "Não existem informações disponíveis"
ETAPA_DA_BUSCA = "cposg search.do"
_LINK_DA_LISTAGEM = "a.linkProcesso"
_INCIDENTE_DO_MODAL = "input#processoSelecionado"

# A página do processo, nos dois graus, traz o cabeçalho ``.unj-entity-header``;
# a de erro, o formulário e as páginas da pasta digital, não. Uma busca no HTML
# bruto basta para achar a classe: a página tem centenas de KB.
_CABECALHO_DO_PROCESSO = re.compile(r"""class=["'][^"']*\bunj-entity-header\b""")
_LIDA_COMO_VAZIA = "lida, a resposta seria um processo sem partes nem movimentações"
# A primeira página de movimentações traz a tabela; as seguintes, a linha de
# metadados. Busca no HTML bruto: a página ainda é parseada por quem a lê.
_MARCAS_DE_MOVIMENTACOES = {
    marca: re.compile(rf"""id=["']{marca}["']""") for marca in ("tabelaMovimentacoesAjax", "metaPaginaMovimentacoes")
}


class MarcacaoInesperadaError(PaginaInesperadaError):
    """A página é a que o fluxo espera, mas a marcação que o código lê nela mudou.

    A listagem sem nenhum processo, o link sem ``processo.codigo``, a página do
    processo sem ``cdProcesso`` e o cursor de movimentações que não avança.
    Ao contrário da página de outro tipo (a de erro do eSAJ com HTTP 200, a
    sessão perdida), um novo pedido devolveria a mesma marcação: o download
    cpopg e cposg do eSAJ não refaz a busca por ela. Vira o mesmo motivo
    ``resposta_inesperada`` da classe base.
    """


def mensagem_do_esaj(soup: HtmlElement) -> str | None:
    """Texto de ``#mensagemRetorno``, o aviso que o eSAJ põe no lugar do resultado; ``None`` sem ele."""
    no = css_first(soup, "#mensagemRetorno")
    return element_text(no, " ", strip=True) if no is not None else None


def datas_dos_julgamentos(html: str) -> list[date]:
    """As datas da tabela "Julgamentos" da página do processo de 2º grau em que a situação é "Julgado...".

    A linha de pauta ("Adiado", "Retirado de pauta") não conta. A página sem a
    tabela (o processo ainda não julgado) devolve a lista vazia.
    """
    julgamentos = julgamentos_do_processo(parse_html(html))
    datas = (ler_data_br(j.data) for j in julgamentos if j.situacao.startswith("Julgado"))
    return [data for data in datas if data is not None]


def parse_cd_processo(html: str) -> str | None:
    """``cdProcesso`` da página de um processo, ou ``None`` quando ela não o traz."""
    entrada = css_first(parse_html(html), 'input[name="cdProcesso"]')
    valor = entrada.get("value") if entrada is not None else None
    return safe_path_component(valor, field="cdProcesso") if valor else None


def pagina_do_processo(tribunal: str, etapa: str, cd_processo: str | None = None) -> PaginaEsperada:
    """A página de um processo, reconhecida pelo cabeçalho ``.unj-entity-header``.

    Args:
        tribunal: Sigla do tribunal, para a mensagem.
        etapa: O pedido que abriu a página (``"cposg show.do"``).
        cd_processo: Quando dado, a página também precisa trazer esse
            ``cdProcesso`` no ``input[name=cdProcesso]``, o que confere que é o
            processo pedido. O cpopg do TJSP não traz esse campo.
    """
    falta = "o cabeçalho do processo (.unj-entity-header)" + (f" ou o cdProcesso {cd_processo}" if cd_processo else "")
    return PaginaEsperada(
        tribunal,
        etapa,
        lambda html: _CABECALHO_DO_PROCESSO.search(html)
        and (cd_processo is None or parse_cd_processo(html) == cd_processo),
        f"a página do processo {cd_processo}" if cd_processo else "a página do processo",
        f"falta {falta}; {_LIDA_COMO_VAZIA}",
    )


def pagina_de_movimentacoes(tribunal: str, etapa: str, numero: int) -> PaginaEsperada:
    """A página ``numero`` do ``carregarMovimentacoesAjax.do`` do cposg.

    A primeira traz a tabela ``#tabelaMovimentacoesAjax``; as seguintes, a
    linha oculta ``#metaPaginaMovimentacoes``. A resposta sem elas, lida, daria
    processo sem movimentações ou com a lista cortada. A página do processo
    também é recusada: depois de "Exibir movimentações" ela traz a mesma
    tabela, mas no lugar do fragmento repetiria o processo.
    """
    marca = "metaPaginaMovimentacoes" if numero > 1 else "tabelaMovimentacoesAjax"
    padrao = _MARCAS_DE_MOVIMENTACOES[marca]
    return PaginaEsperada(
        tribunal,
        etapa,
        lambda html: padrao.search(html) and not _CABECALHO_DO_PROCESSO.search(html),
        "a lista de movimentações",
        f"a página {numero} veio sem #{marca}, ou é a página do processo",
    )


def busca_sem_informacoes(soup: HtmlElement) -> bool:
    """``True`` quando a busca do eSAJ responde "Não existem informações disponíveis"."""
    mensagem = mensagem_do_esaj(soup)
    return mensagem is not None and _SEM_INFORMACOES in mensagem


def listagem_de_processos(soup: HtmlElement) -> HtmlElement | None:
    """``#listagemDeProcessos``, o bloco da busca que lista processos; ``None`` fora dela."""
    return css_first(soup, "div#listagemDeProcessos")


def codigos_dos_links(
    hrefs: Iterable[str], cnj: str, tribunal: str, etapa: str, url: str | None = None
) -> list[str]:
    """``processo.codigo`` de cada link de ``show.do`` que a busca do eSAJ devolve.

    Serve à listagem (``a.linkProcesso`` do cposg, links de ``show.do`` do
    cpopg) e ao formulário da página do processo. O código sai sem validação:
    quem chama o passa por :func:`~juscraper.common.caminhos.safe_path_component`.

    Args:
        hrefs: O ``href`` de cada link, absoluto ou relativo.
        cnj: Número buscado, para a mensagem.
        tribunal: Sigla do tribunal, para a mensagem.
        etapa: O pedido que trouxe os links (``"cposg search.do"``).
        url: Endereço da resposta, quando conhecido.

    Raises:
        MarcacaoInesperadaError: Algum link sem ``processo.codigo``. Sem ele
            não há como abrir nem nomear o processo; a marcação do eSAJ mudou.
    """
    codigos = []
    for href in hrefs:
        codigo = (parse_qs(urlparse(href).query).get("processo.codigo") or [""])[0]
        if not codigo:
            raise MarcacaoInesperadaError(
                f"{tribunal} {etapa}: a busca de {cnj} listou processos, mas sem o código "
                f"(processo.codigo) do link {href!r}.",
                tribunal=tribunal,
                etapa=etapa,
                url=url,
            )
        codigos.append(codigo)
    return codigos


def conferir_busca_refeita(listados: set[str], codigos: Iterable[str], cnj: str, tribunal: str, etapa: str) -> None:
    """Levanta se a busca refeita não lista um processo que uma tentativa anterior listou; anota os novos.

    Sem isto, o processo já listado sairia da tabela em silêncio, ou o número
    sairia ``nao_encontrado``. Uma nova busca pode trazê-lo de volta.

    Args:
        listados: Os códigos das buscas anteriores do número; recebe os desta.
        codigos: Os códigos desta busca; vazio quando ela diz não ter o número.
        cnj: Número buscado, para a mensagem.
        tribunal: Sigla do tribunal, para a mensagem.
        etapa: O pedido da busca (``"cposg search.do"``).

    Raises:
        PaginaInesperadaError: Falta algum dos ``listados``.
    """
    codigos = set(codigos)
    faltam = listados - codigos
    listados |= codigos
    if faltam:
        raise PaginaInesperadaError(
            f"{tribunal} {etapa}: a nova busca de {cnj} não trouxe {', '.join(sorted(faltam))}, "
            "que a anterior listou.",
            tribunal=tribunal,
            etapa=etapa,
        )


def processos_da_busca(
    get: Callable[..., requests.Response], url_cposg: str, cnj: str, tribunal: str,
) -> list[tuple[str, str]] | None:
    """``(cdProcesso, html)`` de cada processo que a busca do cposg devolve por número.

    Junta :func:`buscar_processos` e :func:`abrir_processo`, com os argumentos,
    o ``None`` e os erros das duas.
    """
    processos = buscar_processos(get, url_cposg, cnj, tribunal)
    if processos is None:
        return None
    return [
        (codigo, abrir_processo(get, url_cposg, codigo, tribunal) if html is None else html)
        for codigo, html in processos.items()
    ]


def buscar_processos(
    get: Callable[..., requests.Response],
    url_cposg: str,
    cnj: str,
    tribunal: str,
    conferir_busca: Callable[[str], None] | None = None,
) -> dict[str, str | None] | None:
    """``{cdProcesso: html}`` dos processos que a busca do cposg devolve por número.

    A busca devolve a página do processo, o modal de incidentes
    (``#modalIncidentes``, um ``cdProcesso`` por incidente) ou a listagem
    (``#listagemDeProcessos``, links com ``processo.codigo``). Nos dois
    últimos, o html sai ``None``, e a página vem de :func:`abrir_processo`. A
    página que a busca abre é conferida com :func:`pagina_do_processo`.

    Args:
        get: Faz o GET (``get(url, params=...)``) e devolve a resposta; o
            status de erro levanta nele.
        url_cposg: Endereço da consulta de 2º grau, terminado em barra
            (``https://esaj.tjsp.jus.br/cposg/``).
        cnj: Número CNJ, com ou sem máscara.
        tribunal: Sigla do tribunal, para a mensagem.
        conferir_busca: Recebe o texto da busca antes de qualquer leitura e
            levanta se ele não deve ser lido (o aviso de consultas
            simultâneas, no cposg).

    Returns:
        Os processos na ordem da busca, ou ``None`` quando a busca diz
            "Não existem informações disponíveis". Quem chama decide o que o
            processo ausente vira.

    Raises:
        PaginaInesperadaError: A busca respondeu com outra mensagem do eSAJ
            ou com uma página que não é a do processo (página de erro com
            HTTP 200, formulário, outro processo). Lida ou gravada, daria
            processo sem partes nem movimentações.
        MarcacaoInesperadaError: A listagem ou o modal sem nenhum processo,
            um link sem ``processo.codigo`` (ver :func:`codigos_dos_links`),
            um incidente sem ``value`` ou a página do processo sem
            ``cdProcesso``.
        ValueError: Código impróprio para URL e nome de arquivo (ver
            :func:`~juscraper.common.caminhos.safe_path_component`).
    """
    partes = split_cnj(cnj)
    resposta = get(
        f"{url_cposg}search.do",
        params={
            "conversationId": "",
            "paginaConsulta": "1",
            "localPesquisa.cdLocal": "-1",
            "cbPesquisa": "NUMPROC",
            "tipoNuProcesso": "UNIFICADO",
            "numeroDigitoAnoUnificado": f"{partes['num']}-{partes['dv']}.{partes['ano']}",
            "foroNumeroUnificado": partes["orgao"],
            "dePesquisaNuUnificado": format_cnj(cnj),
            "dePesquisa": "",
            "uuidCaptcha": "",
            "pbEnviar": "Pesquisar",
        },
    )
    if conferir_busca is not None:
        conferir_busca(resposta.text)
    doc = parse_html(resposta.text)
    if busca_sem_informacoes(doc):
        return None
    codigos = _codigos_da_busca(doc, cnj, tribunal, resposta.url)
    esperada = pagina_do_processo(tribunal, ETAPA_DA_BUSCA)
    if codigos is None and esperada.reconhece(resposta.text):
        return {_codigo_da_pagina_aberta(resposta, cnj, tribunal): resposta.text}
    if codigos:
        # O código impróprio levanta aqui, antes de qualquer show.do; o repetido sai uma vez.
        return {safe_path_component(codigo, field="processo.codigo"): None for codigo in codigos}
    if codigos is None or mensagem_do_esaj(doc) is not None:
        raise erro_da_busca(tribunal, ETAPA_DA_BUSCA, problema_da_busca(doc, cnj, esperada), resposta.url)
    # Listagem ou modal vazios. O seletor na mensagem evita que a marcação
    # mudada passe por processo inexistente.
    if listagem_de_processos(doc) is not None:
        problema = f"a busca de {cnj} abriu a listagem sem nenhum processo (nenhum {_LINK_DA_LISTAGEM})"
    else:
        problema = f"a busca de {cnj} abriu o modal de incidentes sem nenhum processo (nenhum {_INCIDENTE_DO_MODAL})"
    raise erro_da_busca(tribunal, ETAPA_DA_BUSCA, problema, resposta.url, MarcacaoInesperadaError)


def erro_da_busca(
    tribunal: str, etapa: str, problema: str, url: str, classe: type[PaginaInesperadaError] = PaginaInesperadaError,
) -> PaginaInesperadaError:
    """O erro da busca ``etapa`` (``"cposg search.do"``), com a mensagem ``"<tribunal> <etapa>: <problema>."``."""
    return classe(f"{tribunal} {etapa}: {problema}.", tribunal=tribunal, etapa=etapa, url=url)


def problema_da_busca(soup: HtmlElement, cnj: str, esperada: PaginaEsperada) -> str:
    """O que a busca trouxe no lugar de ``esperada``: a mensagem do eSAJ, se houver, ou o que falta nela.

    A página de erro do eSAJ com HTTP 200 traz a mensagem em ``#mensagemRetorno``
    e é de outro tipo: o download do TJSP refaz a busca por ela.
    """
    mensagem = mensagem_do_esaj(soup)
    if mensagem is not None:
        return f'o eSAJ respondeu à busca de {cnj} com "{mensagem}"'
    return f"a resposta não é {esperada.descricao}: {esperada.motivo}"


def _codigos_da_busca(doc: HtmlElement, cnj: str, tribunal: str, url: str) -> list[str] | None:
    """Códigos da listagem ou do modal de incidentes; ``None`` fora dos dois.

    A listagem ou o modal sem nenhum processo dá lista vazia.

    Raises:
        MarcacaoInesperadaError: Link da listagem sem ``processo.codigo`` (ver
            :func:`codigos_dos_links`) ou incidente do modal sem ``value``.
    """
    if listagem_de_processos(doc) is not None:
        hrefs = (str(link.get("href") or "") for link in css_select(doc, _LINK_DA_LISTAGEM))
        return codigos_dos_links(hrefs, cnj, tribunal, ETAPA_DA_BUSCA, url)
    if css_first(doc, "#modalIncidentes") is None:
        return None
    codigos = [str(entrada.get("value") or "") for entrada in css_select(doc, _INCIDENTE_DO_MODAL)]
    if "" in codigos:
        posicao = codigos.index("") + 1
        problema = f"a busca de {cnj} listou processos, mas sem o código (value) do {posicao}º incidente do modal"
        raise erro_da_busca(tribunal, ETAPA_DA_BUSCA, problema, url, MarcacaoInesperadaError)
    return codigos


def _codigo_da_pagina_aberta(resposta: requests.Response, cnj: str, tribunal: str) -> str:
    """``cdProcesso`` da busca que abre direto a página do processo.

    Raises:
        MarcacaoInesperadaError: Página do processo sem ``cdProcesso``.
    """
    cd_processo = parse_cd_processo(resposta.text)
    if cd_processo is None:
        raise erro_da_busca(
            tribunal,
            ETAPA_DA_BUSCA,
            f"a página do processo {cnj} que a busca abriu não traz o cdProcesso, "
            "que confere o processo e pede as movimentações",
            resposta.url,
            MarcacaoInesperadaError,
        )
    return cd_processo


def abrir_processo(get: Callable[..., requests.Response], url_cposg: str, codigo: str, tribunal: str) -> str:
    """O html do ``show.do`` de um processo da listagem ou do modal, conferido pelo código."""
    resposta = get(f"{url_cposg}show.do", params={"processo.codigo": codigo})
    esperada = pagina_do_processo(tribunal, "cposg show.do", codigo)
    return exigir_pagina(resposta.text, esperada, url=resposta.url)


def linhas_movimentacao(html: str) -> list[HtmlElement]:
    """Linhas de movimentação da página do processo ou do fragmento AJAX.

    A página do processo do TJAC repete as últimas movimentações em
    ``#tabelaUltimasMovimentacoes``; só ``#tabelaTodasMovimentacoes`` entra.
    O fragmento do ``carregarMovimentacoesAjax.do`` não tem nenhuma das duas.
    """
    doc = parse_html(html)
    raiz = css_first(doc, "#tabelaTodasMovimentacoes")
    return css_select(doc if raiz is None else raiz, "tr.movimentacaoProcesso")


def rota_das_movimentacoes(html_processo: str) -> Literal["pagina", "ajax"] | None:
    """De onde vêm as movimentações da página do processo do cposg.

    ``"ajax"`` quando ela traz ``#containerMovimentacoesAjax``, que o
    navegador enche com ``carregarMovimentacoesAjax.do``, mesmo ao lado de uma
    ``#tabelaTodasMovimentacoes`` (que, vazia, daria processo sem documento);
    ``"pagina"`` quando só traz a tabela; ``None`` sem nenhum dos dois. A rota
    sai da página, e não do tribunal: o mesmo tribunal muda de uma à outra.
    """
    doc = parse_html(html_processo)
    if css_first(doc, "#containerMovimentacoesAjax") is not None:
        return "ajax"
    if css_first(doc, "#tabelaTodasMovimentacoes") is not None:
        return "pagina"
    return None


class ListaAParte(NamedTuple):
    """A lista de movimentações que o eSAJ carrega à parte: o id do container e o seletor da linha."""

    container: str
    linha: str


LISTA_DO_CPOPG = ListaAParte("containerMovimentacoes", "tr.containerMovimentacao")
LISTA_DO_CPOSG = ListaAParte("containerMovimentacoesAjax", "tr.movimentacaoProcesso")


def lista_da_pagina(doc: HtmlElement, lista: ListaAParte) -> HtmlElement | None:
    """O elemento que traz as linhas de movimentação da página; ``None`` quando elas faltam.

    É ``#tabelaTodasMovimentacoes``, onde a lista vem na própria página, ou o
    container de ``lista`` já preenchido. A tabela sem linhas ao lado do
    container não conta: as movimentações são as do container.
    """
    todas = css_first(doc, "#tabelaTodasMovimentacoes")
    container = css_first(doc, f"#{lista.container}")
    if container is None:
        return todas
    return next((no for no in (todas, container) if no is not None and css_first(no, lista.linha) is not None), None)


def falta_a_lista(html: str, lista: ListaAParte) -> bool:
    """Se a página traz o container de ``lista`` e nenhuma linha de movimentação, nem nele nem na tabela ao lado."""
    if lista.container not in html:  # a página que já traz tudo dispensa a leitura
        return False
    doc = parse_html(html)
    return css_first(doc, f"#{lista.container}") is not None and lista_da_pagina(doc, lista) is None


def partir_no_container(html: str, lista: ListaAParte, tribunal: str, etapa: str) -> tuple[str, str] | None:
    """A página que o eSAJ mandou, dividida no ponto do container em que a lista entra; ``None`` se ela já a traz.

    A página sem o container também sai ``None`` (:func:`falta_a_lista`). O
    corte é no texto, e não na árvore, para o resto do arquivo gravado ficar
    como o portal o mandou.

    Raises:
        MarcacaoInesperadaError: Não se acha no HTML o ponto do container. Sem
            o erro, o processo sairia como lido e sem movimentações.
    """
    if not falta_a_lista(html, lista):
        return None
    # O id pode aparecer também num comentário ou num script: vale a tag em que o texto posto depois dela
    # cai mesmo no container.
    for tag in re.finditer(rf"""<\w[^>]*\sid\s*=\s*["']?{lista.container}(?=["'\s>])[^>]*>""", html):
        antes, depois = html[:tag.end()], html[tag.end():]
        marcada = parse_html(f'{antes}<i id="ponto-da-lista"></i>{depois}')
        if css_first(marcada, f"#{lista.container} > #ponto-da-lista") is not None:
            return antes, depois
    raise MarcacaoInesperadaError(
        f"{tribunal} {etapa}: a página do processo não traz as movimentações, e a marcação de "
        f"#{lista.container}, onde elas entrariam, mudou.",
        tribunal=tribunal,
        etapa=etapa,
    )


def juntar_no_container(partes: tuple[str, str], bloco: HtmlElement, botao: re.Pattern[str]) -> str:
    """A página de :func:`partir_no_container` com a lista de ``bloco`` no container e sem o ``botao`` que a pediria."""
    corpo = bloco.find("body")
    antes, depois = partes
    return botao.sub("", f"{antes}{inner_html(bloco if corpo is None else corpo)}{depois}", count=1)


def parse_cursor(html: str) -> str | None:
    """Cursor da próxima página de movimentações do TJSP, ou ``None`` na última.

    A primeira página traz o cursor no link "Mais"; as seguintes, numa linha
    oculta ``#metaPaginaMovimentacoes`` que diz se há mais páginas.
    """
    doc = parse_html(html)
    meta = css_first(doc, "#metaPaginaMovimentacoes")
    if meta is not None:
        if meta.get("data-tem-mais-paginas") != "true":
            return None
        return str(meta.get("data-cursor") or "") or None
    link = css_first(doc, "#linkMaisRecolherMovimentacoes")
    return str(link.get("data-cursor") or "") or None if link is not None else None


def paginas_movimentacoes(
    get: Callable[..., requests.Response], url: str, cd_processo: str, tribunal: str
) -> Iterator[str]:
    """Cada página do ``carregarMovimentacoesAjax.do`` do TJSP, da mais nova à mais antiga.

    Segue o cursor até a última página. Quem só precisa do começo da lista
    para de iterar. Cada página é conferida antes de sair
    (:func:`pagina_de_movimentacoes`); a resposta de outro tipo (erro, sessão
    perdida, página do processo) levanta ``PaginaInesperadaError``. Página
    sem linhas que anuncia outra, ou cursor repetido, levantam
    :class:`MarcacaoInesperadaError`: seguir o cursor não avançaria.
    """
    cursor: str | None = None
    vistos: set[str] = set()
    etapa = f"carregarMovimentacoesAjax.do do cdProcesso {cd_processo}"
    for numero in itertools.count(1):
        params = {"cdProcesso": cd_processo, **({"cursor": cursor} if cursor else {})}
        resposta = get(url, params=params)
        html = exigir_pagina(resposta.text, pagina_de_movimentacoes(tribunal, etapa, numero), url=resposta.url)
        yield html
        cursor = parse_cursor(html)
        if cursor is None:
            return
        sem_linhas = not linhas_movimentacao(html)
        if sem_linhas or cursor in vistos:
            problema = "veio sem movimentações e com" if sem_linhas else "repetiu o"
            raise MarcacaoInesperadaError(
                f"{tribunal} {etapa} {problema} cursor {cursor!r}; a paginação não avançaria.",
                tribunal=tribunal,
                etapa=etapa,
                pagina=numero,
                url=resposta.url,
            )
        vistos.add(cursor)
