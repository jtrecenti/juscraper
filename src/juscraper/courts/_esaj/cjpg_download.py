"""Download do cjpg do eSAJ (consulta de julgados de primeiro grau).

TJSP e TJMS o usam por :class:`juscraper.courts._esaj.cjpg.EsajCjpgScraper`
(#487).
"""
from __future__ import annotations

import html
import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

import requests

from ...core.avisos import avisar
from ...core.download import gravar_arquivo
from ...core.exceptions import BuscaRecusadaError, PaginaInesperadaError
from ...core.failures import descrever_erro, falha_propaga, falha_vira_linha
from ...core.html import HtmlElement, parse_html
from ...core.http import CompressaoNaoSuportadaError
from ...core.intervalo import IntervaloEntrePedidos
from ...utils.cnj import clean_cnj
from ...utils.pagination import (
    ConferenciaDePaginas,
    Contagem,
    Paginas,
    baixar_paginas_pedidas,
    paginas_no_intervalo,
    paginas_restantes,
)
from .cjpg_parse import (
    AVISO_VAZIO_CJPG,
    MARCA_PAGINA_NAO_BAIXADA,
    cjpg_chaves,
    cjpg_ler_paginas,
    cjpg_n_itens,
    cjpg_n_pags,
    cjpg_n_results,
    pagina_baixada,
)
from .cjpg_passadas import MAX_PASSADAS, PassadasDoCjpg, pedir_refazendo_a_busca
from .download import itens_da_pagina_esaj, pasta_da_chamada
from .parse import _raise_page_error
from .pessoas import MAGISTRADOS_CJPG
from .prazos import TENTATIVAS as _TENTATIVAS
from .prazos import TIMEOUT as _TIMEOUT
from .prazos import falha_de_transporte_passageira

if TYPE_CHECKING:
    from ...utils.pagination.retomada import Retomada

__all__ = ["cjpg_download", "fetch_cjpg_first_page"]

logger = logging.getLogger("juscraper.cjpg_download")

PAUSA_ANTES_DE_CONFIRMAR_ZERO = 10.0
"""Segundos entre a busca que voltou vazia e a segunda consulta que confirma o zero, como no tjsp-criminal (#1089)."""

TENTATIVAS_NO_ZERO = 5
"""Consultas à busca que volta sem resultados, contando a primeira, por padrão (``tentativas_no_zero``).

Como no pacote ``tjsp``, de José de Jesus Filho, que repete a busca vazia
até cinco vezes, com pausas crescentes de 30 s.
"""

PAUSA_DO_ZERO = 30.0
"""Base das pausas depois da segunda consulta à busca vazia: 30, 60, 90 s..., como no pacote ``tjsp``."""

ZERO_DEMORADO = 25.0
"""Segundos a partir dos quais a resposta sem resultados tem a marca do tempo estourado do portal (#1089).

Numa rajada de zeros falsos em 16/12/2026, as 16 respostas "nenhum
resultado" a buscas com resultados levaram de 31 a 34 s, como registra o
pacote ``tjsp``, de José de Jesus Filho (cerca de 30 s). Naquela tarde, com
o portal lento, a única resposta certa levou 31 s, e a busca vazia de
verdade, 33 s: o tempo não prova o zero falso, só o torna possível.
"""


def _save_debug_html(response: requests.Response, download_path: str, error: Exception) -> Path:
    timestamp = datetime.now().astimezone().strftime("%Y%m%d%H%M%S")
    debug_file = Path(download_path) / "cjpg_debug" / f"cjpg_primeira_pagina_{timestamp}.html"
    gravar_arquivo(response.text.encode("utf-8"), debug_file)
    logging.getLogger("juscraper.cjpg_download").error(
        "Erro ao extrair número de páginas: %s. HTML salvo em: %s",
        str(error),
        debug_file,
    )
    return debug_file


def _extract_page_count(
    response: requests.Response, download_path: str, tribunal: str, primeira: HtmlElement | None = None
) -> int:
    """Total de páginas da busca, lido da página 1 (``primeira``, se já lida; senão, ``response.content``)."""
    try:
        return cjpg_n_pags(response.content if primeira is None else primeira, tribunal=tribunal)
    except BuscaRecusadaError:
        raise  # a recusa traz a mensagem do portal; não é a página que o código deixou de ler
    except Exception as error:
        # Só a falha da página (fora do formato, parse) vira o erro com o HTML salvo; ImportError e
        # interrupção sobem como vieram, pela matriz de falhas.
        if not falha_vira_linha(error):
            raise
        debug_file = _save_debug_html(response, download_path, error)
        mensagem = f"Erro ao extrair número de páginas: {error}. HTML salvo em: {debug_file}"
        if isinstance(error, PaginaInesperadaError):
            # Mantém o tipo: quem captura ``PaginaInesperadaError`` em volta do ``cjpg`` a recebe.
            raise PaginaInesperadaError(mensagem, tribunal=error.tribunal, etapa=error.etapa) from error
        raise ValueError(mensagem) from error


def _sigla(u_base: str, tribunal: str | None) -> str:
    """``tribunal`` ou, nas chamadas diretas do helper, a sigla tirada do host de ``u_base``."""
    return tribunal or (urlparse(u_base).hostname or "").removesuffix(".jus.br").rsplit(".", 1)[-1].upper()


def _conferida(conferencia: ConferenciaDePaginas, page: int, html_pagina: str) -> str:
    """A página, se é de resultados com linhas e não repete outra; senão, a marca de página não baixada.

    A página reprovada (inclusive a de erro ou captcha, com HTTP 200) tem o
    destino da que falhou em todas as tentativas (:func:`_baixar_pagina`):
    gravada com a marca e o motivo, o parse a recusa, e as demais seguem.
    """
    doc = parse_html(html_pagina)
    if not pagina_baixada(doc):
        return html_pagina
    try:
        _raise_page_error(doc)
        conferencia.conferir(page, cjpg_n_itens(doc), chaves=cjpg_chaves(doc))
    except ValueError as erro:  # inclui PaginaInesperadaError
        logger.warning("cjpg: página %s recusada: %s", page, erro)
        return _marca_nao_baixada(f"página {page} recusada: {descrever_erro(erro)}")
    return html_pagina


def _marca_nao_baixada(mensagem: str) -> str:
    return f'<p id="{MARCA_PAGINA_NAO_BAIXADA}">{html.escape(mensagem)}</p>\n'


def _save_page(path: Path, page: int, html: str) -> None:
    gravar_arquivo(html.encode("utf-8"), path / f"cjpg_{page:05d}.html")


def _baixar_pagina(
    session: requests.Session, url: str, page: int, intervalo: IntervaloEntrePedidos, sleep_time: float
) -> str:
    """:func:`_pedir_pagina`, com a falha de todas as tentativas na marca :data:`MARCA_PAGINA_NAO_BAIXADA`."""
    try:
        return _pedir_pagina(session, url, page, intervalo, sleep_time)
    except PaginaNaoBaixadaError as erro:
        falha = descrever_erro(erro)
    logger.error("cjpg: %s", falha)  # a causa já está na mensagem; sem a pilha, como antes
    return _marca_nao_baixada(falha)


class PaginaNaoBaixadaError(requests.RequestException):
    """A página do cjpg que falhou em todos os pedidos (ou na falha que não passa).

    O último erro fica em ``__cause__``.
    """


def _pedir_pagina(
    session: requests.Session, url: str, page: int, intervalo: IntervaloEntrePedidos, sleep_time: float
) -> str:
    """HTML da página ``page``, com até ``_TENTATIVAS`` pedidos, como no ``cpopg``.

    Cada pedido, a página e as tentativas, sai a ``sleep_time`` ou mais do fim
    do anterior da busca (``intervalo``).

    Status de erro conta como falha: a página de erro do eSAJ, gravada,
    seria lida como página sem resultados. Só a falha passageira
    (:func:`~juscraper.courts._esaj.prazos.falha_de_transporte_passageira`)
    pede de novo; a outra (404, ``TooManyRedirects``) desiste na hora, como
    no cpopg e no cposg. Esgotadas as tentativas, ou na falha que não passa,
    levanta o último erro; :func:`_baixar_pagina` o troca por uma página com a
    marca :data:`MARCA_PAGINA_NAO_BAIXADA`, que
    :func:`~juscraper.courts._esaj.cjpg_parse.cjpg_parse_single` recusa: as
    demais páginas seguem, e a perdida sobe no ``ColetaParcialError`` do
    parse (#460). A resposta comprimida que o urllib3 não descomprime
    (:class:`~juscraper.core.http.CompressaoNaoSuportadaError`) também perde
    só a página, sem nova tentativa. A falha que propaga
    (:func:`~juscraper.core.failures.falha_propaga`) sobe como veio, sem nova tentativa.

    Raises:
        PaginaNaoBaixadaError: Com o número de tentativas e o último erro.
    """
    ultimo_erro: requests.RequestException | CompressaoNaoSuportadaError | None = None
    for tentativa in range(_TENTATIVAS):
        try:
            with intervalo.pedido(sleep_time):
                resposta = session.get(url, timeout=_TIMEOUT)
            resposta.raise_for_status()
        except (requests.RequestException, CompressaoNaoSuportadaError) as erro:
            if falha_propaga(erro):
                raise
            ultimo_erro = erro
            logger.warning("cjpg: página %s, tentativa %s de %s: %s", page, tentativa + 1, _TENTATIVAS, erro)
            if not falha_de_transporte_passageira(erro):
                break
        else:
            return resposta.text
    raise PaginaNaoBaixadaError(
        f"página {page} não baixada após {tentativa + 1} tentativa(s); último erro: {ultimo_erro}"
    ) from ultimo_erro


def fetch_cjpg_first_page(  # noqa: PLR0913 - um parâmetro por filtro do formulário
    *,
    pesquisa: str,
    session: requests.Session,
    u_base: str,
    classe: str | None = None,
    assunto: str | None = None,
    vara: str | None = None,
    id_processo: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    tentativas_no_zero: int = TENTATIVAS_NO_ZERO,
    relator: str | None = None,
) -> requests.Response:
    """Run the CJPG initial GET and return the raw :class:`requests.Response`.

    Shared by :func:`cjpg_download` (continues into paginated download) and
    by the ``count_only=True`` short-circuit in :meth:`~juscraper.courts._esaj.cjpg.EsajCjpgScraper.cjpg`
    (issue #92), which only needs the first-page HTML.

    Returns the response (not just ``.text``) so that the download path can
    persist it to disk and the count-only path can extract ``n_results``
    from ``.text`` without an extra request.

    A busca que volta com o aviso de nenhum resultado é feita de novo,
    depois de :data:`PAUSA_ANTES_DE_CONFIRMAR_ZERO` segundos, e vale a
    resposta nova. O CJPG do TJSP às vezes responde "Não foi encontrado
    nenhum resultado" a uma busca com centenas de sentenças, com os filtros
    preenchidos no formulário; repetida, a busca traz o total (#1089). A
    página não traz nenhum sinal que a distinga da busca vazia de verdade.
    Enquanto volta zero, a busca é repetida até ``tentativas_no_zero``
    consultas, contando a primeira, com pausas de 30, 60, 90 s... depois da
    segunda (:data:`PAUSA_DO_ZERO`), como no pacote ``tjsp``. O
    zero falso chega depois de cerca de 30 s, o tempo estourado do portal:
    se a última resposta ainda é um zero demorado (:data:`ZERO_DEMORADO`),
    um ``UserWarning`` diz que o zero pode ser falso.
    """
    query = _query_da_busca(
        pesquisa=pesquisa, classe=classe, assunto=assunto, vara=vara, id_processo=id_processo,
        data_inicio=data_inicio, data_fim=data_fim, relator=relator,
    )
    intervalo = IntervaloEntrePedidos()
    with intervalo.pedido(0):
        resposta = session.get(f"{u_base}cjpg/pesquisar.do", params=query, timeout=_TIMEOUT)
    consultas = 1
    while _sem_resultados(resposta) and consultas < tentativas_no_zero:
        pausa = _pausa_antes_da_consulta(consultas + 1)
        logger.info(
            "cjpg: a busca voltou sem resultados depois de %.0f s; consulta %d de %d em %.0f s",
            _segundos(resposta), consultas + 1, tentativas_no_zero, pausa,
        )
        nova = _consultar_de_novo(session, f"{u_base}cjpg/pesquisar.do", query, intervalo, pausa)
        if nova is None:
            break  # a nova consulta falhou: vale o zero que já chegou
        resposta, consultas = nova, consultas + 1
    if _sem_resultados(resposta) and _segundos(resposta) >= ZERO_DEMORADO:
        _avisar_zero_demorado(consultas, _segundos(resposta), data_inicio, data_fim)
    return resposta


def _consultar_de_novo(
    session: requests.Session, url: str, query: dict[str, str | None], intervalo: IntervaloEntrePedidos, pausa: float
) -> requests.Response | None:
    """Uma nova consulta à busca que voltou vazia, ou ``None`` se ela falhou (rede, prazo ou status de erro).

    A falha passageira não desfaz o zero que já chegou: sem isso, um prazo
    estourado na confirmação trocava a busca vazia de verdade por um erro.
    """
    try:
        with intervalo.pedido(pausa):
            resposta = session.get(url, params=query, timeout=_TIMEOUT)
    except requests.RequestException as erro:
        if falha_propaga(erro) or not falha_de_transporte_passageira(erro):
            raise
        logger.warning("cjpg: a nova consulta à busca vazia falhou (%s); vale o zero que já chegou", erro)
        return None
    if not resposta.ok:
        logger.warning("cjpg: a nova consulta à busca vazia voltou %s; vale o zero que já chegou", resposta.status_code)
        return None
    return resposta


def _pausa_antes_da_consulta(consulta: int) -> float:
    """A pausa antes da consulta de número ``consulta`` (a 2.ª, a 3.ª...) da busca que voltou vazia."""
    if consulta == 2:
        return PAUSA_ANTES_DE_CONFIRMAR_ZERO
    return PAUSA_DO_ZERO * (consulta - 2)


def _sem_resultados(resposta: requests.Response) -> bool:
    """A resposta com o aviso de nenhum resultado; a página com resultados não é lida (o download a lê uma vez só)."""
    return resposta.ok and b"divDadosResultado" not in resposta.content and AVISO_VAZIO_CJPG.presente(resposta.text)


def _segundos(resposta: requests.Response) -> float:
    return resposta.elapsed.total_seconds()


def _avisar_zero_demorado(consultas: int, ultima: float, data_inicio: str | None, data_fim: str | None) -> None:
    vezes = "uma vez" if consultas == 1 else f"em {consultas} consultas"
    # Com ``auto_chunk``, cada janela tem a sua busca: as datas dizem qual zerou (#1099).
    datas = f" de {data_inicio or '...'} a {data_fim or '...'}" if data_inicio or data_fim else ""
    avisar(
        f"cjpg: a busca{datas} voltou sem resultados {vezes}, a última depois de {ultima:.0f} s. "
        "O portal responde \"Não foi encontrado nenhum resultado\" quando a busca estoura o tempo dele "
        "(cerca de 30 s), e o zero pode ser falso; se esperava resultados, repita a busca mais tarde "
        "(docs/condutas-dos-sistemas.qmd, \"Bloqueio, CAPTCHA e erro com cara de 'nenhum resultado'\").",
        UserWarning,
    )


def _query_da_busca(  # noqa: PLR0913 - um parâmetro por filtro do formulário
    *,
    pesquisa: str,
    classe: str | None,
    assunto: str | None,
    vara: str | None,
    id_processo: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    relator: str | None,
) -> dict[str, str | None]:
    """Os parâmetros do ``cjpg/pesquisar.do``, os da página 1 e os da nova consulta das passadas."""
    id_processo_str = clean_cnj(id_processo) if id_processo is not None else ''
    return {
        'conversationId': '',
        'dadosConsulta.pesquisaLivre': pesquisa,
        'tipoNumero': 'UNIFICADO',
        'numeroDigitoAnoUnificado': id_processo_str[:15],
        'foroNumeroUnificado': id_processo_str[-4:],
        'dadosConsulta.nuProcesso': id_processo_str,
        'classeTreeSelection.values': classe,
        'assuntoTreeSelection.values': assunto,
        'dadosConsulta.dtInicio': data_inicio,
        'dadosConsulta.dtFim': data_fim,
        'varasTreeSelection.values': vara,
        **MAGISTRADOS_CJPG.campos_indexados(relator),
        'dadosConsulta.ordenacao': 'DESC',
    }


def cjpg_download(  # noqa: PLR0913 - um parâmetro por filtro do formulário
    pesquisa: str,
    session: requests.Session,
    u_base: str,
    download_path: str,
    sleep_time: float = 0.5,
    classe: str | None = None,
    assunto: str | None = None,
    vara: str | None = None,
    id_processo: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    paginas: Paginas | None = None,
    tribunal: str | None = None,
    retomada: Retomada | None = None,
    max_passadas: int = MAX_PASSADAS,
    tentativas_no_zero: int = TENTATIVAS_NO_ZERO,
    relator: str | None = None,
) -> str:
    """Download cases from the eSAJ first-instance jurisprudence search (TJSP, TJMS).

    Internal helper — the public scraper entry point
    (:meth:`~juscraper.courts._esaj.cjpg.EsajCjpgScraper.cjpg_download`) runs the
    pydantic validation (``INPUT_CJPG``, with TJSP's 120-char limit) before calling this function.
    Direct callers must validate ``pesquisa`` upstream.

    ``classe``/``assunto``/``vara`` chegam ja como CSV (ou ``None``); a coercao
    de ``int``/``list`` -> CSV acontece no schema (:class:`InputCJPGEsaj`) via
    :data:`IdFiltro`. Refs #232.

    Cada página a partir da 2 tem até cinco pedidos. A que falha em todos,
    e a que chega sem ser página de resultados, sem linhas dentro do total ou
    repetindo outra, é gravada com o motivo, e o parse a recusa
    (``cjpg_parse_manager``): o parse do diretório levanta
    ``ColetaParcialError`` com as demais.

    A página que vem sem sentenças ou fora da busca (a sessão perdeu a busca)
    é pedida de novo depois de uma nova consulta. Sem ``paginas`` (todas as
    páginas), as decisões distintas são comparadas com o total anunciado:
    se faltam, novas passadas pela busca, até ``max_passadas`` contando a
    primeira (:class:`~.cjpg_passadas.PassadasDoCjpg`); se ainda faltam, um
    ``UserWarning`` diz quantas.

    Com ``retomada``, as páginas vão para a pasta dela pelo laço comum
    (:func:`~juscraper.utils.pagination.baixar_paginas_pedidas`), como a
    tabela do ``cjpg``; a página que falha em todos os pedidos, ou chega
    reprovada, para a coleta, com o que está na pasta
    (``ColetaParcialError``), e a retomada a pede de novo.

    Raises:
        ValueError: If the page count cannot be extracted from the first-page
            HTML. The response is saved for diagnosis before raising.
    """
    r0 = fetch_cjpg_first_page(
        pesquisa=pesquisa,
        session=session,
        u_base=u_base,
        classe=classe,
        assunto=assunto,
        vara=vara,
        id_processo=id_processo,
        data_inicio=data_inicio,
        data_fim=data_fim,
        tentativas_no_zero=tentativas_no_zero,
        relator=relator,
    )
    # Um intervalo para os pedidos da busca depois da página 1: as demais páginas e as tentativas de cada uma.
    intervalo = IntervaloEntrePedidos()
    intervalo.marcar_pedido()  # a página 1, que acabou de chegar
    sigla = _sigla(u_base, tribunal)
    # Uma leitura só da página 1, para a contagem e a conferência. As linhas e
    # as chaves saem antes da contagem, que pode tirar as linhas da sopa.
    primeira = parse_html(r0.content)
    n_itens_1, chaves_1 = cjpg_n_itens(primeira), cjpg_chaves(primeira)
    n_pags = _extract_page_count(r0, download_path, sigla, primeira)
    if retomada is not None:
        baixar_paginas_pedidas(
            paginas,
            lambda page: _pedir_pagina(session, _url_da_pagina(u_base, page), page, intervalo, sleep_time),
            # Na sopa já contada: sem as linhas, o resumo e o aviso dão o mesmo total.
            Contagem(n_pags=n_pags, n_resultados=cjpg_n_results(primeira, tribunal=sigla)),
            tribunal=sigla,
            ler_parcial=cjpg_ler_paginas,
            sleep_time=sleep_time,
            pagina_1=r0.text,
            itens_da_pagina=itens_da_pagina_esaj(cjpg_n_itens, cjpg_chaves),
            itens="sentenças",
            retomada=retomada,
            intervalo=intervalo,
        )
        return str(retomada.pasta)

    def abrir_busca() -> str:
        """Abre a busca de novo na sessão (a consulta da página 1) e devolve a página 1, ou a marca da não baixada."""
        return _baixar_pagina(session, str(r0.request.url), 1, intervalo, sleep_time)

    def pedir(page: int) -> str:
        return _baixar_pagina(session, _url_da_pagina(u_base, page), page, intervalo, sleep_time)

    with pasta_da_chamada(download_path, "cjpg") as path:
        if n_pags == 0:
            _save_page(path, 1, r0.text)
            return str(path)

        paginas_list = paginas_no_intervalo(paginas, n_pags, tribunal=sigla)
        # Cada página gravada tem de ser de resultados, com linhas dentro do total
        # e sem repetir outra (``docs/_dev/contagem-e-conferencia.md`` > **Conferência de cada resposta**).
        conferencia = ConferenciaDePaginas(sigla, n_pags=n_pags, itens="sentenças")
        # Sem ``paginas``, a busca inteira: as decisões distintas contra o total anunciado (#1089).
        passadas = (
            PassadasDoCjpg(
                path, sigla, cjpg_n_results(primeira, tribunal=sigla), abrir_busca, pedir,
                max_passadas=max_passadas,
            )
            if paginas is None and n_pags > 1
            else None
        )

        first_page_in_range = 1 in paginas_list
        if first_page_in_range:
            conferencia.conferir(1, n_itens_1, chaves=chaves_1)
            _save_page(path, 1, r0.text)
            if passadas is not None:
                passadas.linhas_da_primeira_passada(n_itens_1, chaves_1)

        progresso = paginas_restantes(paginas_list, 1, descricao="Baixando documentos")
        for page in progresso:
            pagina = _conferida(conferencia, page, pedir_refazendo_a_busca(page, pedir, abrir_busca))
            _save_page(path, page, pagina)
            if passadas is not None:
                passadas.pagina_da_primeira_passada(page, pagina)
        if passadas is not None:
            passadas.completar()
        return str(path)


def _url_da_pagina(u_base: str, page: int) -> str:
    return f"{u_base}cjpg/trocarDePagina.do?pagina={page}&conversationId="
