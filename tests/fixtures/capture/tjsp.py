"""Capture samples for TJSP across all public endpoints.

TJSP exposes four public methods (``cjsg``, ``cjpg``, ``cpopg``, ``cposg``).
This script exercises each flow against the live eSAJ host and dumps raw
responses under ``tests/tjsp/samples/<endpoint>/``.

Run from repo root::

    python -m tests.fixtures.capture.tjsp

Override the CNJ of test via ``--cnj`` if the default is retired::

    python -m tests.fixtures.capture.tjsp --cnj 1000149-71.2024.8.26.0346

The script is intentionally linear — each endpoint is a separate function,
and ``main()`` calls them in order. If one flow breaks (e.g., eSAJ returns
503), the others still produce samples.
"""
from __future__ import annotations

import argparse
import functools
import json
import logging
import re
import tempfile
import time
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from lxml.html import tostring

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, RetryExhaustedError
from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html
from juscraper.core.http import USER_AGENT_DO_JUSCRAPER
from juscraper.courts._esaj.pasta import _ACESSO_NAO_VALIDADO, parse_parametros_pasta
from juscraper.courts._esaj.processo import busca_sem_informacoes, paginas_movimentacoes, processos_da_busca

# Mesmos headers que o raspador do TJSP manda ao eSAJ (``headers_por_perfil``), com o UA de
# Chrome: o eSAJ responde diferente a UAs que não são de navegador, e os matchers de payload
# dos contratos dependem disso.
from juscraper.courts.tjsp.client import HEADERS_DE_CHROME as TJSP_CHROME_HEADERS
from juscraper.courts.tjsp.eproc.acordao import URL_DO_DOCUMENTO as EPROC_URL_DO_DOCUMENTO
from juscraper.courts.tjsp.eproc.busca import (
    INTERVALO_MINIMO_DO_EPROC,
    ORIGEM_COLEGIO_RECURSAL,
    ORIGEM_PRIMEIRO_GRAU,
    ORIGEM_SEGUNDO_GRAU,
    TIPO_ACORDAO,
    TIPO_MONOCRATICA,
    BuscaNoEproc,
    Periodo,
    corpo_da_busca,
)
from juscraper.courts.tjsp.eproc.busca import URL as EPROC_URL
from juscraper.courts.tjsp.eproc.coleta import ColetaNoEproc
from juscraper.courts.tjsp.eproc.parse import ler_pagina as ler_pagina_do_eproc
from juscraper.courts.tjsp.eproc.parse import ler_tabela as ler_tabela_do_eproc
from tests.tjsp._arvore_contract import NO_ESPERADO

from ._esaj_cpopg import capture_cpopg_partes, com_reu_preso
from ._pseudonimizar import TEXTO_OMITIDO, lote_pseudonimizado, zerar_documentos
from ._util import (
    SEM_CASCHECKED,
    build_session,
    capture_acordao_samples,
    capture_cjpg_sem_campo,
    capture_cjsg_duas_instancias,
    capture_cjsg_samples,
    capture_getarquivo_nao_pdf,
    dump,
    dump_por_processo,
    fetch_cjpg_page1,
    fetch_cjsg_pages,
    make_tjsp_cjsg_body,
    samples_dir_for,
    serializar_recorte,
)

logger = logging.getLogger(__name__)

ESAJ_BASE = "https://esaj.tjsp.jus.br/"
# O ``cd_acordao`` da primeira linha de cjsg/single_page.html, para a página do CAS de getArquivo.do.
ACORDAO_SEM_CASCHECKED = "20401626"
# Mensagem de ``verificarAcessoMovimentacao.do`` quando a sessão não listou as movimentações.
OPERACAO_RECUSADA = "Não foi possível executar esta operação".encode()

# CNJ used by the existing integration tests (tests/tjsp/test_cpopg_integration.py).
# If it disappears from the TJSP index, pass --cnj to override.
DEFAULT_CNJ = "1000149-71.2024.8.26.0346"

# Número sem processo no TJSP, para a busca "Não existem informações disponíveis".
CPOPG_CNJ_INEXISTENTE = "0000001-12.2024.8.26.0100"

# O que derruba um cenário sem parar os outros: rede e HTTP, disco, as conferências
# da captura (``RuntimeError``), a página fora do esperado (``ValueError``) e as
# desistências do raspador (retentativas esgotadas, desafio anti-bot).
_FALHAS_DO_CENARIO = (
    requests.RequestException,
    OSError,
    RuntimeError,
    ValueError,
    RetryExhaustedError,
    BotChallengeBlockedError,
)


# ---------- cjsg ---------------------------------------------------------

def capture_cjsg() -> None:
    """Capture cjsg samples via the shared helper with the TJSP body/headers."""
    capture_cjsg_samples(
        tribunal="tjsp",
        base_url=ESAJ_BASE,
        headers=TJSP_CHROME_HEADERS,
        body_builder=make_tjsp_cjsg_body,
        monocratica_query="usucapiao extraordinario predio rural familia",
    )
    # Ementa curta com a palavra "resultados" na 1a página (observado em
    # 14/11/2026 com "direito" e só o Colégio Recursal): a contagem não pode tomar
    # a célula da ementa pela paginação.
    _, resps = fetch_cjsg_pages(
        build_session(headers=TJSP_CHROME_HEADERS), ESAJ_BASE, "direito",
        body_builder=lambda pesquisa, **kw: make_tjsp_cjsg_body(pesquisa, origens=("R",), **kw),
    )
    if "BONIFICAÇÃO POR RESULTADOS" not in resps[0].text:
        # Sem a ementa, o sample deixaria de exercitar a regressão.
        logger.info("[tjsp] cjsg ementa_com_resultados: a 1a página mudou; sample mantido")
    else:
        dump(samples_dir_for("tjsp", "cjsg") / "ementa_com_resultados.html", resps[0].content)
        logger.info("[tjsp] cjsg ementa_com_resultados ('direito', segundo_grau=False) → saved")
    capture_cjsg_duas_instancias(
        "tjsp", ESAJ_BASE, "overbooking", headers=TJSP_CHROME_HEADERS, body_builder=make_tjsp_cjsg_body,
        data_inicio="10/03/2025", data_fim="14/03/2025",
    )
    capture_cjsg_sem_ementa()
    capture_cjsg_numero_recurso()


# Recurso com um acórdão só (julgado em 01/10/2026), usado no filtro ``numero_recurso``.
CJSG_NUMERO_RECURSO = "1507541-25.2025.8.26.0425"


def capture_cjsg_numero_recurso() -> None:
    """Grava ``cjsg/numero_recurso.html``: busca só pelo número do recurso.

    O filtro vai em ``dados.nuProcOrigem``. Em 27/11/2026, a busca trouxe uma
    linha, com o próprio recurso no ``processo``.
    """
    _, resps = fetch_cjsg_pages(
        build_session(headers=TJSP_CHROME_HEADERS), ESAJ_BASE, "",
        body_builder=lambda pesquisa, **kw: make_tjsp_cjsg_body(
            pesquisa, numero_recurso=CJSG_NUMERO_RECURSO, **kw
        ),
    )
    linhas = BeautifulSoup(resps[0].text, "html.parser").find_all("tr", class_="fundocinza1")
    if len(linhas) != 1 or CJSG_NUMERO_RECURSO not in resps[0].text:
        # Sem o recurso como única linha, o sample deixaria de mostrar o filtro.
        logger.info("[tjsp] cjsg numero_recurso: %s linhas; sample mantido", len(linhas))
        return
    dump(samples_dir_for("tjsp", "cjsg") / "numero_recurso.html", resps[0].content)
    logger.info("[tjsp] cjsg numero_recurso (%s) → saved", CJSG_NUMERO_RECURSO)


def capture_cjsg_sem_ementa() -> None:
    """Grava ``cjsg/sem_ementa.html``: 1a página com acórdãos com e sem ementa.

    O acórdão sem ementa vem sem a linha ``Ementa:``; o ``N/A`` do eSAJ fica
    só no texto oculto de "ementa sem formatação". Em 26/11/2026, esta busca
    trouxe 9 de 20 linhas assim.
    """
    _, resps = fetch_cjsg_pages(
        build_session(headers=TJSP_CHROME_HEADERS), ESAJ_BASE, "roubo",
        body_builder=lambda pesquisa, **kw: make_tjsp_cjsg_body(
            pesquisa, data_inicio="01/03/2021", data_fim="03/03/2021", **kw
        ),
    )
    linhas = BeautifulSoup(resps[0].text, "html.parser").find_all("tr", class_="fundocinza1")
    com_ementa = sum(
        bool(linha.find("strong", string=lambda texto: "Ementa:" in (texto or ""))) for linha in linhas
    )
    if not 0 < com_ementa < len(linhas):
        # Sem as duas formas na página, o sample deixaria de exercitar o caso.
        logger.info("[tjsp] cjsg sem_ementa: %s de %s linhas com ementa; sample mantido", com_ementa, len(linhas))
        return
    dump(samples_dir_for("tjsp", "cjsg") / "sem_ementa.html", resps[0].content)
    logger.info("[tjsp] cjsg sem_ementa: %s de %s linhas sem ementa → saved", len(linhas) - com_ementa, len(linhas))


# ---------- cjpg ---------------------------------------------------------

def _fetch_cjpg_page_n(session: requests.Session, page: int) -> requests.Response:
    url = f"{ESAJ_BASE}cjpg/trocarDePagina.do"
    params: dict[str, str] = {"pagina": str(page), "conversationId": ""}
    r = session.get(url, params=params, timeout=60)
    r.raise_for_status()
    return r


def capture_cjpg_single_page() -> None:
    """Grava ``cjpg/single_page.html``: busca cujos resultados cabem numa página de 10.

    Em 26/11/2026, "jurimétrica" trouxe 2 sentenças. A busca antiga
    ("usucapiao extraordinario predio rural familia juizado") já não trazia
    nenhuma. Confere pelas linhas da página, e não por ``cjpg_n_results``.
    """
    session = build_session(headers=TJSP_CHROME_HEADERS)
    resposta = fetch_cjpg_page1(session, ESAJ_BASE, "jurimétrica")
    linhas = BeautifulSoup(resposta.content, "html.parser").select("#divDadosResultado tr.fundocinza1")
    if not 0 < len(linhas) < 10:
        # Com 10 linhas pode haver página 2, e o sample deixaria de exercitar o caso.
        logger.info("[tjsp] cjpg single_page: %s linhas na 1a página; sample mantido", len(linhas))
        return
    dump(samples_dir_for("tjsp", "cjpg") / "single_page.html", resposta.content)
    logger.info("[tjsp] cjpg single_page ('jurimétrica', %s resultado(s)) → saved", len(linhas))


def capture_cjpg_sentenca_sem_bens() -> None:
    """Grava ``cjpg/sentenca_nao_foram_encontrados.html``: sentenças que citam "não foram encontrados".

    A frase é um dos marcadores de busca sem resultado. Em 26/11/2026, a busca
    trouxe "Resultados 1 a 10 de 102853", e a contagem dava 0 porque lia o
    texto das sentenças.
    """
    session = build_session(headers=TJSP_CHROME_HEADERS)
    resposta = fetch_cjpg_page1(session, ESAJ_BASE, '"não foram encontrados bens"')
    if "não foram encontrados" not in resposta.text:
        # Sem a frase, o sample deixaria de exercitar o caso.
        logger.info("[tjsp] cjpg sentenca_nao_foram_encontrados: frase ausente na 1a página; sample mantido")
        return
    dump(samples_dir_for("tjsp", "cjpg") / "sentenca_nao_foram_encontrados.html", resposta.content)
    logger.info("[tjsp] cjpg sentenca_nao_foram_encontrados → saved")


def capture_cjpg() -> None:
    """Capture cjpg samples (typical multi-page, single-page, no-results).

    Each scenario runs in its own try/except so a flaky 500 on one request
    (common on the TJSP cjpg paginator) does not abort the rest. Uses a
    fresh session per scenario — shared cookies across unrelated queries
    make the server drop state more often than not.
    """
    dest = samples_dir_for("tjsp", "cjpg")

    # Typical multi-page — tried once with a fresh session and a sleep
    # between page 1 and page 2, because the paginator is stateful.
    try:
        session = build_session(headers=TJSP_CHROME_HEADERS)
        r1 = fetch_cjpg_page1(session, ESAJ_BASE, "dano moral")
        dump(dest / "results_normal_page_01.html", r1.content)
        time.sleep(1.5)
        r2 = _fetch_cjpg_page_n(session, 2)
        dump(dest / "results_normal_page_02.html", r2.content)
        logger.info("[tjsp] cjpg typical ('dano moral') → 2 pages saved")
    except _FALHAS_DO_CENARIO as exc:
        logger.warning("[tjsp] cjpg typical FAILED: %s", exc)

    try:
        capture_cjpg_single_page()
    except _FALHAS_DO_CENARIO as exc:
        logger.warning("[tjsp] cjpg single_page FAILED: %s", exc)

    try:
        capture_cjpg_sentenca_sem_bens()
    except _FALHAS_DO_CENARIO as exc:
        logger.warning("[tjsp] cjpg sentenca_nao_foram_encontrados FAILED: %s", exc)

    try:
        session = build_session(headers=TJSP_CHROME_HEADERS)
        r_none = fetch_cjpg_page1(session, ESAJ_BASE, "juscraper_probe_zero_hits_xyzqwe")
        dump(dest / "no_results.html", r_none.content)
        logger.info("[tjsp] cjpg no_results → saved")
    except _FALHAS_DO_CENARIO as exc:
        logger.warning("[tjsp] cjpg no_results FAILED: %s", exc)

    try:
        capture_cjpg_sem_campo("tjsp", build_session(headers=TJSP_CHROME_HEADERS), ESAJ_BASE)
    except _FALHAS_DO_CENARIO as exc:
        logger.warning("[tjsp] cjpg sem_campo FAILED: %s", exc)

    try:
        capture_cjpg_disponibilizacao_sem_data()
    except _FALHAS_DO_CENARIO as exc:
        logger.warning("[tjsp] cjpg disponibilizacao_1899 FAILED: %s", exc)


# O texto da sentença no cjpg: a prévia e o texto inteiro, cada um num ``<span>`` de ``div align="justify"``.
_SENTENCA_DO_CJPG = re.compile(r'(<div align="justify"[^>]*>\s*<span>).*?(</span>)', re.S)


def capture_cjpg_disponibilizacao_sem_data() -> None:
    """Grava ``cjpg/disponibilizacao_1899.html``: a página 1 das sentenças de 30/12/1899, sem termo.

    É como o eSAJ grava a data que falta: 65 sentenças "disponibilizadas" nesse
    dia em 19/12/2026, de processos de 2007 a 2015. O texto das sentenças, que
    cita réus e testemunhas pelo nome, vira :data:`TEXTO_OMITIDO`: o contrato
    lê só os dados de cada processo.
    """
    session = build_session(headers=TJSP_CHROME_HEADERS)
    resposta = fetch_cjpg_page1(session, ESAJ_BASE, "", data_inicio="30/12/1899", data_fim="30/12/1899")
    html = _SENTENCA_DO_CJPG.sub(rf"\g<1>{TEXTO_OMITIDO}\g<2>", resposta.content.decode("utf-8"))
    dump(samples_dir_for("tjsp", "cjpg") / "disponibilizacao_1899.html", html.encode("utf-8"))
    logger.info("[tjsp] cjpg disponibilizacao_1899 → saved")


# ---------- cpopg html ---------------------------------------------------

@lote_pseudonimizado()
def capture_cpopg_html(cnj: str) -> None:
    """Capture cpopg samples.

    Fetches ``search.do`` for ``cnj`` and the ``show.do`` of the first link
    returned (saved as ``show_real.html``, which no test reads). As duas
    páginas do processo saem pseudonimizadas juntas.
    """
    dest = samples_dir_for("tjsp", "cpopg")
    session = build_session(headers=TJSP_CHROME_HEADERS)

    # search
    num, dv = cnj.split("-", maxsplit=1)[0], cnj.split("-")[1][:2]
    ano = cnj.split(".")[1]
    orgao = cnj.rsplit(".", maxsplit=1)[-1]
    params = {
        "conversationId": "",
        "cbPesquisa": "NUMPROC",
        "numeroDigitoAnoUnificado": f"{num}-{dv}.{ano}",
        "foroNumeroUnificado": orgao,
        "dadosConsulta.valorConsultaNuUnificado": cnj,
        "dadosConsulta.valorConsulta": "",
        "dadosConsulta.tipoNuProcesso": "UNIFICADO",
    }
    r_search = session.get(f"{ESAJ_BASE}cpopg/search.do", params=params, timeout=60)
    r_search.raise_for_status()
    dump(dest / "search.html", r_search.content)
    logger.info("[tjsp] cpopg html search for %s → saved", cnj)

    # Número sem processo: "Não existem informações disponíveis" (#460). Numa
    # sessão nova: na mesma, logo depois da busca acima, o eSAJ responde
    # "Foram identificadas multiplas consultas simultâneas" (30/11/2026).
    params_inexistente = {
        **params,
        "numeroDigitoAnoUnificado": "0000001-12.2024",
        "foroNumeroUnificado": "0100",
        "dadosConsulta.valorConsultaNuUnificado": CPOPG_CNJ_INEXISTENTE,
    }
    r_inexistente = build_session(headers=TJSP_CHROME_HEADERS).get(
        f"{ESAJ_BASE}cpopg/search.do", params=params_inexistente, timeout=60
    )
    r_inexistente.raise_for_status()
    if not busca_sem_informacoes(parse_html(r_inexistente.content)):
        raise RuntimeError(
            f"[tjsp] {CPOPG_CNJ_INEXISTENTE}: esperava 'Não existem informações disponíveis'; "
            "search_sem_informacoes.html não foi regravado"
        )
    dump(dest / "search_sem_informacoes.html", r_inexistente.content)
    logger.info("[tjsp] cpopg html search for %s → saved", CPOPG_CNJ_INEXISTENTE)

    # parse the search response to discover the processo.codigo param
    # (simplified: regex over the HTML; scraper uses BeautifulSoup but we
    # just need the codes for sample capture)
    codigos = re.findall(r"processo\.codigo=([A-Za-z0-9]+)", r_search.text)
    if not codigos:
        logger.info("[tjsp] cpopg html: no processo.codigo in search response for %s", cnj)
        return
    # fetch show.do for first code only — extra codes add noise
    cd = codigos[0]
    r_show = session.get(
        f"{ESAJ_BASE}cpopg/show.do",
        params={"processo.codigo": cd},
        timeout=60,
    )
    r_show.raise_for_status()
    dump(dest / "show_real.html", r_show.content)
    logger.info("[tjsp] cpopg html show for codigo=%s → saved", cd)


def capture_cpopg_busca_com_erro() -> None:
    """``search.do`` do cpopg que responde HTTP 200 com a página de erro do eSAJ (``#mensagemRetorno``).

    A página de erro que passa ao refazer a busca ("Não foi possível executar
    esta operação") não se provoca. A de tipo de pesquisa inválido tem a mesma
    marcação (o formulário com ``#mensagemRetorno``, sem listagem nem
    processo) e sai sempre que ``dadosConsulta.tipoNuProcesso`` não é um tipo
    do eSAJ (30/11/2026: "O tipo de pesquisa informado é inválido.").

    Raises:
        RuntimeError: Status diferente de 200, ou HTTP 200 sem
            ``#mensagemRetorno``; nada é gravado.
    """
    dest = samples_dir_for("tjsp", "cpopg")
    session = build_session(headers=TJSP_CHROME_HEADERS)
    session.get(f"{ESAJ_BASE}cpopg/open.do", timeout=60)
    num, dv_ano = DEFAULT_CNJ.split("-")
    params = {
        "conversationId": "",
        "cbPesquisa": "NUMPROC",
        "numeroDigitoAnoUnificado": f"{num}-{dv_ano[:7]}",
        "foroNumeroUnificado": DEFAULT_CNJ[-4:],
        "dadosConsulta.valorConsultaNuUnificado": DEFAULT_CNJ,
        "dadosConsulta.valorConsulta": "",
        "dadosConsulta.tipoNuProcesso": "INVALIDO",
    }
    resposta = session.get(f"{ESAJ_BASE}cpopg/search.do", params=params, timeout=60)
    if resposta.status_code != 200 or b"mensagemRetorno" not in resposta.content:
        raise RuntimeError(
            "[tjsp] esperava em cpopg/search.do com tipo inválido a página com #mensagemRetorno, "
            f"veio HTTP {resposta.status_code} sem ela; nada foi gravado"
        )
    dump(dest / "search_mensagem_de_erro.html", resposta.content)
    logger.info("[tjsp] cpopg html search com erro → saved")


# Processo com "Outros assuntos" no bloco maisDetalhes, que vira a coluna
# ``outros_assuntos``. Em 26/11/2026, o show.do dele trazia o campo.
CPOPG_CNJ_OUTROS_ASSUNTOS = "1009367-76.2017.8.26.0344"


def _paginas_do_cpopg_download(cnj: str, padrao: str = "*.html") -> list[bytes]:
    """As páginas do processo como o ``cpopg_download`` as salva, com as movimentações juntadas."""
    with tempfile.TemporaryDirectory() as pasta:
        jus.scraper("tjsp", download_path=pasta).cpopg_download(cnj)
        return [arquivo.read_bytes() for arquivo in Path(pasta).rglob(padrao)]


def capture_cpopg_outros_assuntos() -> None:
    """Grava ``cpopg/show_outros_assuntos.html`` como o ``cpopg_download`` o salva.

    O download junta à página as movimentações que o eSAJ carrega à parte
    (``carregarMovimentacoesAjax.do``); o arquivo é o que o parser lê na
    pasta de download; o :func:`~._util.dump` troca os nomes.
    """
    salvos = _paginas_do_cpopg_download(CPOPG_CNJ_OUTROS_ASSUNTOS)
    if len(salvos) != 1:
        logger.info("[tjsp] cpopg outros_assuntos: %s arquivos salvos; sample mantido", len(salvos))
        return
    html = salvos[0]
    if b"Outros assuntos" not in html:
        # Sem o campo, o sample deixaria de exercitar a coluna outros_assuntos.
        logger.warning("[tjsp] cpopg outros_assuntos: a página não traz mais o campo; sample mantido")
        return
    dump(samples_dir_for("tjsp", "cpopg") / "show_outros_assuntos.html", html)
    logger.info("[tjsp] cpopg outros_assuntos (%s) → saved", CPOPG_CNJ_OUTROS_ASSUNTOS)


# Ação penal de 2011 cuja última movimentação, "Trânsito em Julgado ao Réu",
# vem em 30/12/1899, depois da distribuição de 21/02/2011: é como o eSAJ grava
# a data que falta (21/12/2026; ``_esaj.parse.DATA_AUSENTE``).
CPOPG_CNJ_MOVIMENTACAO_1899 = "0000607-71.2011.8.26.0246"
CPOPG_CODIGO_MOVIMENTACAO_1899 = "6UY0B00GV0000"


def capture_cpopg_movimentacao_1899() -> None:
    """Grava ``cpopg/movimentacao_1899.html`` como o ``cpopg_download`` o salva, só com quatro movimentações.

    Ficam as duas primeiras e as duas últimas (a última é a de 30/12/1899),
    para o sample não carregar as outras 214, que citam pessoas no texto; o
    :func:`~._util.dump` troca os nomes.

    Raises:
        RuntimeError: O download não salvou a página do processo, ou a última
            movimentação não está mais em 30/12/1899; nada é gravado.
    """
    salvos = _paginas_do_cpopg_download(CPOPG_CNJ_MOVIMENTACAO_1899, f"*_{CPOPG_CODIGO_MOVIMENTACAO_1899}.html")
    if len(salvos) != 1:
        raise RuntimeError(f"[tjsp] cpopg movimentacao_1899: {len(salvos)} páginas do processo salvas")
    soup = BeautifulSoup(salvos[0], "lxml")
    # As linhas que o parser lê (``_movement_rows`` do ``cpopg_parse``).
    linhas = soup.select("tr.containerMovimentacao")
    if len(linhas) < 4 or "30/12/1899" not in linhas[-1].get_text():
        raise RuntimeError("[tjsp] cpopg movimentacao_1899: a última movimentação não está mais em 30/12/1899")
    for linha in linhas[2:-2]:
        linha.decompose()
    html = serializar_recorte(soup)
    dump(samples_dir_for("tjsp", "cpopg") / "movimentacao_1899.html", html.encode("utf-8"))
    logger.info("[tjsp] cpopg movimentacao_1899 (%s) → saved", CPOPG_CNJ_MOVIMENTACAO_1899)


# Processos criminais com os blocos que o cpopg lê pelo cabeçalho da tabela.
# Em 16/12/2026, a ação penal trazia os dados da delegacia (comunicação de
# prisão em flagrante), duas audiências (uma redesignada), o histórico de
# classes do auto de prisão em flagrante à ação penal e um incidente com CNJ
# (restituição de coisas apreendidas), com a distribuição "Direcionada". A
# execução da pena trazia um incidente sem CNJ ("Progressão de Regime - 00001")
# e um recurso (agravo de execução penal); a busca do número lista também a
# ação penal, e o ``processo.codigo`` escolhe a execução.
CPOPG_SECOES = {
    "show_criminal.html": (
        "1500176-41.2026.8.26.0535",
        None,
        ("Dados da delegacia", "Redesignada", "Auto de Prisão em Flagrante", "a class=\"incidente\""),
    ),
    "show_execucao.html": (
        "0001238-53.2018.8.26.0542",
        "150001RIT0000",
        ("Dados da delegacia", "Progressão de Regime", "Agravo de Execução Penal"),
    ),
}


def com_marcadores(*marcadores: str) -> Callable[[HtmlElement], None]:
    """O ``conferir`` de :func:`~._esaj_cpopg.capture_cpopg_partes` que recusa a página sem algum dos ``marcadores``."""

    def conferir(doc: HtmlElement) -> None:
        html = tostring(doc, encoding="unicode")
        if faltam := [marcador for marcador in marcadores if marcador not in html]:
            raise RuntimeError(f"a página não traz mais {faltam}")

    return conferir


def capture_cpopg_secoes() -> None:
    """Grava os samples de :data:`CPOPG_SECOES`: audiências, histórico de classes, incidentes e delegacia."""
    for nome, (cnj, codigo, marcadores) in CPOPG_SECOES.items():
        capture_cpopg_partes("tjsp", cnj, nome, com_marcadores(*marcadores), codigo=codigo)


# Ação penal com 6 partes, 3 na tabela principal, e três réus com a marca
# "Réu Preso" (16/12/2026).
CPOPG_CNJ_REU_PRESO = "1505615-65.2026.8.26.0395"
# Ação penal extinta (2006) cuja página não mostra o réu, só o Autor e dois
# advogados em linhas soltas, com o rótulo "Advogado" (16/12/2026).
CPOPG_CNJ_REU_OCULTO = "0013603-76.2006.8.26.0408"
# Rótulos da parte acusada, como no ``RE_TIPO_REU`` do tjsp-criminal.
_TIPO_REU = re.compile(
    r"^(r[ée]us?|r[ée]s|acusad|averiguad|indiciad|denunciad|querelad|autora? do fato|investigad|flagrantead"
    r"|conduzid|sentenciad|apenad|executad)",
    re.I,
)


def com_reu_oculto(doc: HtmlElement) -> None:
    """Recusa a página que mostra o réu ou que não traz a defesa em linha solta.

    Raises:
        RuntimeError: Alguma parte tem rótulo de réu, ou nenhuma linha tem o rótulo "Advogado".
    """
    tipos = [element_text(rotulo, strip=True) for rotulo in css_select(doc, "span.tipoDeParticipacao")]
    if any(_TIPO_REU.match(tipo) for tipo in tipos):
        raise RuntimeError(f"a página mostra o réu: {tipos}")
    if not any(tipo.startswith("Advogad") for tipo in tipos):
        raise RuntimeError(f"a página não traz a defesa em linha solta: {tipos}")


def capture_cpopg_partes_criminais() -> None:
    """Grava ``cpopg/search_reu_preso.html`` e ``cpopg/search_reu_oculto.html``.

    Ver :func:`~._esaj_cpopg.capture_cpopg_partes`.
    """
    capture_cpopg_partes("tjsp", CPOPG_CNJ_REU_PRESO, "search_reu_preso.html", com_reu_preso)
    capture_cpopg_partes("tjsp", CPOPG_CNJ_REU_OCULTO, "search_reu_oculto.html", com_reu_oculto)


# ---------- cposg html ---------------------------------------------------

@lote_pseudonimizado()
def capture_cposg_html(cnj: str) -> None:
    """Capture cposg samples.

    Flow: GET ``open.do?gateway=true`` (warm up cookies) → GET ``search.do``
    → GET ``show.do`` per link. Only the common ``listagemDeProcessos``
    variant is captured automatically; modal (``modalIncidentes``) and
    simple variants require specific CNJs — capture those manually and
    save as ``search_modal.html`` / ``search_simple.html`` if needed. As
    páginas do processo saem pseudonimizadas juntas.
    """
    dest = samples_dir_for("tjsp", "cposg")
    session = build_session(headers=TJSP_CHROME_HEADERS)

    r_open = session.get(f"{ESAJ_BASE}cposg/open.do", params={"gateway": "true"}, timeout=60)
    r_open.raise_for_status()
    dump(dest / "open.html", r_open.content)
    logger.info("[tjsp] cposg html open → saved")

    num, dv = cnj.split("-", maxsplit=1)[0], cnj.split("-")[1][:2]
    ano = cnj.split(".")[1]
    orgao = cnj.rsplit(".", maxsplit=1)[-1]
    params = {
        "conversationId": "",
        "paginaConsulta": "1",
        "localPesquisa.cdLocal": "-1",
        "cbPesquisa": "NUMPROC",
        "tipoNuProcesso": "UNIFICADO",
        "numeroDigitoAnoUnificado": f"{num}-{dv}.{ano}",
        "foroNumeroUnificado": orgao,
        "dePesquisaNuUnificado": cnj,
        "dePesquisa": "",
        "uuidCaptcha": "",
        "pbEnviar": "Pesquisar",
    }
    r_search = session.get(f"{ESAJ_BASE}cposg/search.do", params=params, timeout=60)
    r_search.raise_for_status()
    dump(dest / "search_listagem.html", r_search.content)
    logger.info("[tjsp] cposg html search for %s → saved", cnj)

    codigos = re.findall(r"processo\.codigo=([A-Za-z0-9]+)", r_search.text)
    if not codigos:
        # Try alternative selector for the "simple" response variant
        codigos = re.findall(r"cdProcesso[\"']\s+value=[\"']([A-Za-z0-9]+)", r_search.text)
    if not codigos:
        logger.info("[tjsp] cposg html: no process code found in search response for %s", cnj)
        return

    # A página do processo deixa as movimentações para o carregarMovimentacoesAjax.do,
    # que só responde à sessão que abriu o processo (aqui, a da busca).
    cd_movimentacoes = re.search(r"cdProcessoMovimentacoes = '([A-Za-z0-9]+)'", r_search.text)
    if cd_movimentacoes:
        paginas = paginas_movimentacoes(
            lambda url, **kw: session.get(url, timeout=60, **kw),
            f"{ESAJ_BASE}cposg/carregarMovimentacoesAjax.do", cd_movimentacoes.group(1), "TJSP",
        )
        for numero, pagina in enumerate(paginas, start=1):
            dump(dest / f"movimentacoes_pagina_{numero}.html", pagina.encode("utf-8"))
            logger.info("[tjsp] cposg html movimentações página %s → saved", numero)

    cd = codigos[0]
    r_show = session.get(
        f"{ESAJ_BASE}cposg/show.do",
        params={"processo.codigo": cd},
        timeout=60,
    )
    r_show.raise_for_status()
    dump(dest / "show.html", r_show.content)
    logger.info("[tjsp] cposg html show for codigo=%s → saved", cd)


# Principal com dois agravos de instrumento, de CNJ próprio, que a busca de 2º grau lista; e uma ação
# originária do tribunal cuja página declara que não há 1ª instância, subprocessos nem apensos.
VINCULOS_PRINCIPAL = "0016674-44.2023.8.26.0100"
VINCULOS_SEM_NENHUM = "2293941-83.2023.8.26.0000"


def capture_cposg_vinculos() -> None:
    """Grava a busca do principal (``search_vinculos.html``), as páginas dos agravos e a ação originária."""
    dest = samples_dir_for("tjsp", "cposg")
    session = build_session(headers=TJSP_CHROME_HEADERS)
    get = functools.partial(session.get, timeout=60)
    get(f"{ESAJ_BASE}cposg/open.do", params={"gateway": "true"}).raise_for_status()
    buscas: list[requests.Response] = []

    def guardar(url: str, **kwargs: Any) -> requests.Response:
        time.sleep(3)
        resposta = get(url, **kwargs)
        resposta.raise_for_status()
        if url.endswith("search.do"):
            buscas.append(resposta)
        return resposta

    agravos = processos_da_busca(guardar, f"{ESAJ_BASE}cposg/", VINCULOS_PRINCIPAL, "TJSP") or []
    originaria = processos_da_busca(guardar, f"{ESAJ_BASE}cposg/", VINCULOS_SEM_NENHUM, "TJSP") or []
    if len(agravos) != 2 or len(originaria) != 1:
        raise RuntimeError(f"[tjsp] vinculos: esperados 2 agravos e 1 ação, vieram {len(agravos)} e {len(originaria)}")
    arquivos = {
        "search_vinculos.html": buscas[0].content,
        **{f"vinculos_agravo_{n}.html": html.encode("utf-8") for n, (_, html) in enumerate(agravos, start=1)},
        "vinculos_sem_nenhum.html": originaria[0][1].encode("utf-8"),
    }
    # "Paulo" sobra em "São Paulo": é também o prenome de um advogado dos agravos.
    with lote_pseudonimizado(ignorar=("Paulo",)):
        dump_por_processo(dest, arquivos, [[nome for nome in arquivos if nome != "vinculos_sem_nenhum.html"]])


# ---------- acordao (movimentacao) --------------------------------------

# modal_incidentes: apelação com dois embargos, o 50000 já unificado ao principal.
# embargos_no_incidente: acórdão dos embargos ainda no incidente; trocar de
# processo quando o eSAJ o unificar. Detalhes na docstring de
# tests/tjsp/test_acordao_contract.py.
ACORDAO_CASOS = [
    ("modal_incidentes", "1502870-48.2020.8.26.0161", "21/09/2026"),
    ("modal_incidentes", "1502870-48.2020.8.26.0161", "22/09/2026"),
    ("modal_incidentes", "1502870-48.2020.8.26.0161", "28/10/2026"),
    ("embargos_no_incidente", "1041967-28.2025.8.26.0100", "25/11/2026"),
]


def capture_acordao() -> None:
    """Capture the acórdão route, plus the page for a document not yet listed.

    ``verificarAcessoMovimentacao.do`` só libera documento que a sessão já
    listou; sem as movimentações carregadas ele devolve uma página HTML.
    """
    capture_acordao_samples("tjsp", ACORDAO_CASOS)
    capture_verificar_acesso_nao_listado()
    capture_getarquivo_nao_pdf(
        "tjsp", build_session(headers=TJSP_CHROME_HEADERS), ESAJ_BASE, ACORDAO_SEM_CASCHECKED, SEM_CASCHECKED
    )


def capture_verificar_acesso_nao_listado() -> None:
    """Grava a recusa de ``verificarAcessoMovimentacao.do`` sem as movimentações carregadas.

    Se o eSAJ devolver a URL da pasta digital, avisa e o sample gravado fica
    como está.

    Raises:
        RuntimeError: Status diferente de 200, ou HTTP 200 sem a recusa nem a
            URL da pasta; nada é gravado.
    """
    cnj = "1502870-48.2020.8.26.0161"
    session = build_session(headers=TJSP_CHROME_HEADERS)
    session.get(f"{ESAJ_BASE}cposg/search.do", params={
        "conversationId": "", "paginaConsulta": "1", "localPesquisa.cdLocal": "-1",
        "cbPesquisa": "NUMPROC", "tipoNuProcesso": "UNIFICADO",
        "numeroDigitoAnoUnificado": cnj[:15], "foroNumeroUnificado": cnj[-4:],
        "dePesquisaNuUnificado": cnj, "dePesquisa": "", "uuidCaptcha": "", "pbEnviar": "Pesquisar",
    }, timeout=60)
    r = session.get(f"{ESAJ_BASE}cposg/verificarAcessoMovimentacao.do", params={
        "cdDocumento": "16", "origemRecurso": "M", "cdProcesso": "RI009HVDD0000", "conversationId": "",
    }, timeout=60)
    if r.status_code == 200 and r.text.strip().startswith(f"{ESAJ_BASE}pastadigital/"):
        logger.warning(
            "[tjsp] verificarAcesso liberou o documento sem as movimentações carregadas; "
            "verificar_acesso_nao_listado.html fica como está"
        )
        return
    if r.status_code != 200 or OPERACAO_RECUSADA not in r.content:
        raise RuntimeError(
            f"[tjsp] esperava a recusa de verificarAcessoMovimentacao.do, veio HTTP {r.status_code} sem ela; "
            "nada foi gravado"
        )
    dump(samples_dir_for("tjsp", "acordao") / "verificar_acesso_nao_listado.html", r.content)
    logger.info("[tjsp] acordao: verificarAcesso sem movimentações carregadas → saved")


# ---------- documentos públicos (peças do cpopg e sentença do cjpg) -------

# O processo dos samples cpopg/movimentacoes_pagina_{1,2,3}.html: a página 1 traz
# um documento com senha (190277046) e um público, a 3 outro público.
DOCUMENTOS_CD_PROCESSO = "1W001DU0E0000"
DOCUMENTOS_PUBLICOS = ("186579563", "175634201")
# O primeiro resultado de cjpg/results_normal_page_01.html (atributo ``name``).
SENTENCA_NAME = "3I0006RUY0000-126--167379827"


def _redirecionamento(session: requests.Session, url: str, params: dict) -> str:
    """``Location`` do 302 que leva à página da pasta digital."""
    resposta = session.get(url, params=params, allow_redirects=False, timeout=60)
    if resposta.status_code != 302:
        raise RuntimeError(f"{url}: esperava 302, veio {resposta.status_code}")
    return resposta.headers["Location"]


def gravar_acesso_nao_validado(resposta: requests.Response) -> None:
    """Grava ``documentos/acesso_nao_validado.html`` se ``resposta`` for a recusa da pasta, como no raspador.

    Se vier a pasta (com ``parametros``), avisa e o sample gravado fica como
    está.

    Raises:
        RuntimeError: Status diferente de 200, ou HTTP 200 sem a recusa nem a
            pasta; nada é gravado.
    """
    if resposta.status_code == 200 and parse_parametros_pasta(resposta.text) is not None:
        logger.warning("[tjsp] a pasta abriu sem listar o documento; acesso_nao_validado.html fica como está")
        return
    if resposta.status_code != 200 or _ACESSO_NAO_VALIDADO.encode() not in resposta.content:
        raise RuntimeError(
            f"[tjsp] esperava a recusa da pasta ({_ACESSO_NAO_VALIDADO!r}), veio HTTP {resposta.status_code} "
            "sem ela; nada foi gravado"
        )
    dump(samples_dir_for("tjsp", "documentos") / "acesso_nao_validado.html", resposta.content)


def capture_documentos() -> None:
    """Capture the pasta digital pages behind the public documents.

    Saves under ``tests/tjsp/samples/documentos/``: for each public document
    of the cpopg samples, the ``Location`` of ``abrirDocumentoVinculadoMovimentacao.do``
    and the pasta page it leads to; the refusal for a document that the
    session has not listed; and the same pair for the cjpg sentence. The
    pasta pages carry the process number and the document tree, no names.
    The PDF itself is not saved: the tests only need a body starting with
    ``%PDF``.
    """
    dest = samples_dir_for("tjsp", "documentos")
    redirecionamentos: dict[str, str] = {}
    abrir = f"{ESAJ_BASE}cpopg/abrirDocumentoVinculadoMovimentacao.do"

    # Sem listar as movimentações: a recusa.
    session = build_session(headers=TJSP_CHROME_HEADERS)
    resposta = session.get(
        abrir, params={"processo.codigo": DOCUMENTOS_CD_PROCESSO, "cdDocumento": DOCUMENTOS_PUBLICOS[0]}, timeout=60,
    )
    gravar_acesso_nao_validado(resposta)
    time.sleep(1.5)

    session = build_session(headers=TJSP_CHROME_HEADERS)
    session.get(f"{ESAJ_BASE}cpopg/show.do", params={"processo.codigo": DOCUMENTOS_CD_PROCESSO}, timeout=60)
    cursor: str | None = None
    while True:
        time.sleep(1.5)
        params = {"processo.codigo": DOCUMENTOS_CD_PROCESSO}
        if cursor:
            params["cursor"] = cursor
        pagina = session.get(f"{ESAJ_BASE}cpopg/carregarMovimentacoesAjax.do", params=params, timeout=60).text
        achado = re.search(r'id="cursorMovimentacoesPaginado"[^>]*value="([^"]*)"|data-cursor="([^"]*)"', pagina)
        cursor = next((g for g in achado.groups() if g), None) if achado else None
        if not cursor:
            break
    for cd in DOCUMENTOS_PUBLICOS:
        time.sleep(1.5)
        local = _redirecionamento(session, abrir, {"processo.codigo": DOCUMENTOS_CD_PROCESSO, "cdDocumento": cd})
        redirecionamentos[f"movimentacao_{cd}"] = local
        time.sleep(1.5)
        dump(dest / f"pasta_{cd}.html", session.get(local, timeout=60).content)

    session = build_session(headers=TJSP_CHROME_HEADERS)
    cd_processo, cd_foro, nm_alias, cd_documento = SENTENCA_NAME.split("-")
    local = _redirecionamento(
        session,
        f"{ESAJ_BASE}cjpg/obterArquivo.do",
        {"cdProcesso": cd_processo, "cdForo": cd_foro, "nmAlias": nm_alias, "cdDocumento": cd_documento},
    )
    redirecionamentos[f"sentenca_{cd_documento}"] = local
    time.sleep(1.5)
    dump(dest / f"pasta_{cd_documento}.html", session.get(local, timeout=60).content)
    dump(dest / "redirecionamentos.json", json.dumps(redirecionamentos, indent=1).encode())
    logger.info("[tjsp] documentos: %s redirecionamentos em %s", len(redirecionamentos), dest)


# ---------- árvores de seleção (*TreeSelect.do) --------------------------

# Nós que o recorte mantém além dos primeiros de cada lista: o nó que
# tests/tjsp/test_arvore_contract.py confere em cada árvore e, em classes_2, a
# folha selecionável na raiz de test_arvore_contract.py. O eSAJ muda a ordem
# dos nós entre respostas, então os primeiros de cada lista não são estáveis.
ARVORE_NOS_EXTRAS: dict[str, tuple[str, ...]] = {arvore: (no,) for arvore, (no, _) in NO_ESPERADO.items()}
ARVORE_NOS_EXTRAS["classes_2"] += ("12227",)

# Itens mantidos em cada <ul> da árvore, além dos de ARVORE_NOS_EXTRAS.
ARVORE_ITENS_POR_LISTA = 2


def recortar_arvore(html: str, nos_extras: tuple[str, ...]) -> str:
    """Recorta a árvore: os primeiros ``<li>`` de cada ``<ul>``, mais os que levam a ``nos_extras``.

    Os nós mantidos saem com textos e atributos intactos; o HTML é
    reserializado por :func:`~tests.fixtures.capture._util.serializar_recorte`.
    """
    soup = BeautifulSoup(html, "html.parser")
    caminhos: set[int] = set()  # id() dos <li> que levam a um nó extra
    for no in nos_extras:
        alvo = soup.find("span", id=re.compile(rf"_tree_node_{re.escape(no)}$"))
        if alvo is None:
            raise ValueError(f"nó {no} ausente da árvore")
        caminhos.update(id(item) for item in alvo.find_parents("li"))
    for lista in soup.find_all("ul"):
        if lista.decomposed:
            continue
        for posicao, item in enumerate(lista.find_all("li", recursive=False)):
            if posicao >= ARVORE_ITENS_POR_LISTA and id(item) not in caminhos:
                item.decompose()
    return serializar_recorte(soup)


def capture_arvores() -> None:
    """Grava ``arvore/<arvore>_min.html``: o recorte de cada árvore de ``TREE_ENDPOINTS`` do TJSP.

    Árvore que falha (erro HTTP, nó extra ausente) mantém o sample anterior;
    as outras seguem.
    """
    dest = samples_dir_for("tjsp", "arvore")
    session = build_session(headers=TJSP_CHROME_HEADERS)
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    for arvore, rota in jus.scraper("tjsp").TREE_ENDPOINTS.items():
        time.sleep(1.5)
        nos_extras = ARVORE_NOS_EXTRAS[arvore]
        try:
            resposta = session.get(f"{ESAJ_BASE}{rota}", timeout=120)
            resposta.raise_for_status()
            resposta.encoding = "utf-8"
            recorte = recortar_arvore(resposta.text, nos_extras)
        except (requests.RequestException, ValueError) as exc:
            logger.warning("[tjsp] árvore %s FAILED: %s; sample mantido", arvore, exc)
            continue
        cabecalho = (
            f"<!-- Recorte da resposta real de {rota} do TJSP, capturada em\n"
            f"     {hoje} (UTF-8) e recortada por capture_arvores, em tests/fixtures/capture/tjsp.py:\n"
            f"     mantidos os {ARVORE_ITENS_POR_LISTA} primeiros <li> de cada <ul> e os que levam\n"
            f"     aos nós {', '.join(nos_extras)}. -->\n"
        )
        dump(dest / f"{arvore}_min.html", (cabecalho + recorte).encode("utf-8"))
        logger.info("[tjsp] árvore %s: %s → %s bytes", arvore, len(resposta.content), len(recorte.encode()))


# ---------- eproc (cjpg e cjsg com fonte="eproc") ------------------------

# O texto da decisão (a sentença vem inteira) cita as partes e sai do sample,
# como no STM; o campo longo que fica (a ementa) é cortado neste tamanho. A
# resposta de 100 decisões do 1º grau chega a 3 MB.
EPROC_TEXTO_MAXIMO = 300
EPROC_TEXTO_CORTADO = " [texto cortado no sample]"
# As listas do formulário de busca avançada (classes, relatores, órgãos; no
# 1º grau, 400 KB) ficam com as primeiras opções: o parser não as lê.
EPROC_OPCOES_MANTIDAS = 3


def _so_uma_quebra(texto: str | None) -> str | None:
    """O texto só de espaços (a indentação da página) reduzido a uma quebra ou a um espaço."""
    if texto is None or texto.strip():
        return texto
    return "\n" if "\n" in texto else (" " if texto else texto)


def _encurtar_eproc(conteudo: bytes, *, texto_inteiro: bool = False) -> bytes:
    """A resposta do eproc sem o texto das decisões, sem o menu de ações e com as listas curtas.

    O parser não lê o menu de cada decisão (inteiro teor, citação, PDF) nem as
    listas do formulário. O texto da decisão vira :data:`TEXTO_OMITIDO`, o
    campo longo cortado guarda a abertura, com o aviso no fim, e os CPFs e as
    OABs saem zerados (:func:`zerar_documentos`). A indentação vira uma quebra só. O resto da página fica como veio, e
    a leitura do sample tem de dar o mesmo total, as mesmas facetas e as
    mesmas decisões que a da resposta. Com ``texto_inteiro``, a ementa e a
    decisão ficam sem corte.
    """
    doc = parse_html(conteudo)
    for menu in css_select(doc, "span.menu-actions-responsive"):
        menu.drop_tree()
    for lista in css_select(doc, "#divPesquisaAvancada select"):
        for opcao in list(lista)[EPROC_OPCOES_MANTIDAS:]:
            lista.remove(opcao)
    for elemento in doc.iter():
        if elemento.tag != "script":
            elemento.text = _so_uma_quebra(elemento.text)
        elemento.tail = _so_uma_quebra(elemento.tail)
    for valor in [] if texto_inteiro else css_select(doc, "div.resValue"):
        pai = valor.getparent()
        rotulo = css_first(pai, "div.resLabel") if pai is not None else None
        texto = element_text(valor)
        if rotulo is not None and element_text(rotulo) == "DECISÃO":
            novo = TEXTO_OMITIDO
        # O campo com link ou bloco dentro (o número do processo) fica inteiro.
        elif len(texto) > EPROC_TEXTO_MAXIMO and not css_select(valor, "a, div"):
            novo = texto[:EPROC_TEXTO_MAXIMO] + EPROC_TEXTO_CORTADO
        else:
            continue
        for filho in list(valor):
            valor.remove(filho)
        valor.text = novo
    # Em texto, e não com ``encoding=``, que tira o ``<meta>`` do charset; sem ele, a libxml2 lê em ISO-8859-1.
    html = tostring(doc, encoding="unicode", doctype="<!DOCTYPE html>", method="html")
    encurtado = zerar_documentos(html).encode("iso-8859-1", "xmlcharrefreplace")
    antes, depois = ler_pagina_do_eproc(conteudo), ler_pagina_do_eproc(encurtado)
    if (antes.total, antes.facetas, antes.ids) != (depois.total, depois.facetas, depois.ids):
        raise RuntimeError("eproc: o corte do sample mudou o total, as facetas ou as decisões da página")
    return encurtado


def _pedir_ao_eproc(sessao: requests.Session, respostas: list[bytes]) -> Callable[[list[tuple[str, str]]], bytes]:
    """O ``POST`` da busca, como o raspador o faz, guardando cada resposta em ``respostas``, na ordem."""

    def pedir(corpo: list[tuple[str, str]]) -> bytes:
        time.sleep(1)
        resposta = sessao.post(EPROC_URL, data=corpo, timeout=180)
        resposta.raise_for_status()
        respostas.append(resposta.content)
        return resposta.content

    return pedir


def capture_eproc() -> None:
    """Respostas da busca de jurisprudência do eproc do TJSP (``fonte="eproc"``).

    Cada cenário é um pedido com o corpo e o ``User-Agent`` do raspador (no
    ``cjsg``, o acórdão, o ``tipo_decisao`` padrão), gravado sem o texto das
    decisões (:func:`_encurtar_eproc`). A divisão grava a coleta inteira de
    uma busca de dois dias com mais de 100 decisões, na ordem dos pedidos: a
    busca, o dia de até 100, o dia acima de 100 e os lotes do órgão julgador dele.
    """
    respostas: list[bytes] = []
    pedir = _pedir_ao_eproc(build_session(headers={"User-Agent": USER_AGENT_DO_JUSCRAPER}), respostas)
    dia = date(2026, 12, 1)
    cenarios = {
        ("cjpg", "eproc_resultados.html"): (BuscaNoEproc((ORIGEM_PRIMEIRO_GRAU,), "usucapião"), dia, dia),
        # Processo do Juizado da Fazenda Pública: o número vem em texto, sem o link da consulta.
        ("cjpg", "eproc_numero_sem_link.html"): (
            BuscaNoEproc((ORIGEM_PRIMEIRO_GRAU,), processo="6100002-17.2026.8.26.0404"), None, None
        ),
        ("cjpg", "eproc_sem_resultados.html"): (BuscaNoEproc((ORIGEM_PRIMEIRO_GRAU,), "xyzzyqwertyuiop"), dia, dia),
        ("cjsg", "eproc_segundo_grau.html"): (
            BuscaNoEproc((ORIGEM_SEGUNDO_GRAU,), "usucapião", tipo_documento=TIPO_ACORDAO), dia, dia
        ),
        ("cjsg", "eproc_colegio_recursal.html"): (
            BuscaNoEproc((ORIGEM_COLEGIO_RECURSAL,), "plano de saúde", tipo_documento=TIPO_ACORDAO),
            dia,
            date(2026, 12, 5),
        ),
        ("cjsg", "eproc_duas_instancias.html"): (
            BuscaNoEproc((ORIGEM_SEGUNDO_GRAU, ORIGEM_COLEGIO_RECURSAL), "overbooking", tipo_documento=TIPO_ACORDAO),
            dia,
            date(2026, 12, 5),
        ),
    }
    for (endpoint, nome), (busca, inicio, fim) in cenarios.items():
        bruto = pedir(corpo_da_busca(busca, Periodo(inicio, fim)))
        # O extrator lê "ATRASO", do assunto "Atraso de vôo", como nome de pessoa.
        with lote_pseudonimizado(ignorar=("ATRASO",)):
            dump(samples_dir_for("tjsp", endpoint) / nome, _encurtar_eproc(bruto))
        logger.info("[tjsp] eproc %s %s salvo", endpoint, nome)

    respostas.clear()
    ColetaNoEproc(
        pedir,
        BuscaNoEproc((ORIGEM_COLEGIO_RECURSAL,), "dano moral", tipo_documento=TIPO_ACORDAO),
        date(2026, 12, 1),
        date(2026, 12, 2),
    ).coletar(None, ler_tabela_do_eproc)
    destino = samples_dir_for("tjsp", "cjsg")
    for numero, bruto in enumerate(respostas, start=1):
        dump(destino / f"eproc_divisao_{numero:02d}.html", _encurtar_eproc(bruto))
    logger.info("[tjsp] eproc divisão: %d respostas salvas", len(respostas))


# Uma decisão de cada tipo do 2º grau, pelo número do processo, com o texto sem corte. Escolhidas à mão em
# 25/12/2026, curtas e sem nome de parte nem de advogado. Ao trocar uma, leia o sample inteiro antes de commitar.
EPROC_TEXTOS_INTEIROS = {
    "acordao": ("4002460-93.2025.8.26.0266", TIPO_ACORDAO),
    "monocratica": ("4166742-39.2026.8.26.0000", TIPO_MONOCRATICA),
}


def capture_eproc_texto_completo() -> None:
    """Grava ``eproc_texto_completo_<tipo>.html``: a busca de um processo do 2º grau, com ``DECISÃO`` sem corte."""
    pedir = _pedir_ao_eproc(build_session(headers={"User-Agent": USER_AGENT_DO_JUSCRAPER}), [])
    for nome, (processo, tipo) in EPROC_TEXTOS_INTEIROS.items():
        time.sleep(INTERVALO_MINIMO_DO_EPROC)
        busca = BuscaNoEproc((ORIGEM_SEGUNDO_GRAU,), processo=processo, tipo_documento=tipo)
        bruto = pedir(corpo_da_busca(busca, Periodo(None, None)))
        if len(ler_pagina_do_eproc(bruto).linhas) != 1:
            raise RuntimeError(f"eproc: o processo {processo} já não traz uma decisão só; escolha outro")
        destino = samples_dir_for("tjsp", "cjsg") / f"eproc_texto_completo_{nome}.html"
        dump(destino, _encurtar_eproc(bruto, texto_inteiro=True))
        logger.info("[tjsp] %s salvo", destino.name)


# O inteiro teor em HTML de um acórdão de cada origem, pelo ``id_jurisprudencia``, e a página de erro, que é a
# resposta ao id que o portal não conhece. Escolhidos à mão em 25/12/2026: o do 2º grau é entre empresas. O portal
# oculta os nomes das pessoas físicas, mas não o endereço nem o número de outros processos delas: ao trocar um, leia
# o sample inteiro antes de commitar.
EPROC_DOCUMENTOS = {
    "acordao": "611797019274600030661166890086",
    "colegio_recursal": "611796411063894319447375287437",
    "erro": "1" * 30,
}


def capture_eproc_documentos() -> None:
    """Grava ``eproc_documento_<nome>.html``: os inteiros teores de :data:`EPROC_DOCUMENTOS`, sem corte."""
    sessao = build_session(headers={"User-Agent": USER_AGENT_DO_JUSCRAPER})
    for nome, id_jurisprudencia in EPROC_DOCUMENTOS.items():
        time.sleep(INTERVALO_MINIMO_DO_EPROC)
        resposta = sessao.get(f"{EPROC_URL_DO_DOCUMENTO}{id_jurisprudencia}", timeout=180)
        resposta.raise_for_status()
        # O extrator lê "NEOENERGIA ELEKTRO", uma empresa, como nome de pessoa.
        with lote_pseudonimizado(ignorar=("ELEKTRO",)):
            dump(samples_dir_for("tjsp", "cjsg") / f"eproc_documento_{nome}.html", resposta.content)
        logger.info("[tjsp] eproc_documento_%s.html salvo", nome)


# ---------- orchestrator -------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cnj", default=DEFAULT_CNJ, help="CNJ for cpopg/cposg captures")
    parser.add_argument(
        "--skip",
        nargs="*",
        default=[],
        choices=[
            "cjsg", "cjpg", "cpopg_html", "cpopg_busca_com_erro", "cpopg_outros_assuntos",
            "cpopg_partes_criminais", "cpopg_secoes", "cpopg_movimentacao_1899",
            "cposg_html", "cposg_vinculos", "acordao", "documentos", "arvores", "eproc", "eproc_texto_completo",
            "eproc_documentos",
        ],
        help="Flows to skip",
    )
    args = parser.parse_args()

    flows = [
        ("cjsg", capture_cjsg),
        ("cjpg", capture_cjpg),
        ("cpopg_html", lambda: capture_cpopg_html(args.cnj)),
        ("cpopg_busca_com_erro", capture_cpopg_busca_com_erro),
        ("cpopg_outros_assuntos", capture_cpopg_outros_assuntos),
        ("cpopg_secoes", capture_cpopg_secoes),
        ("cpopg_partes_criminais", capture_cpopg_partes_criminais),
        ("cpopg_movimentacao_1899", capture_cpopg_movimentacao_1899),
        ("cposg_html", lambda: capture_cposg_html(args.cnj)),
        ("cposg_vinculos", capture_cposg_vinculos),
        ("acordao", capture_acordao),
        ("documentos", capture_documentos),
        ("arvores", capture_arvores),
        ("eproc", capture_eproc),
        ("eproc_texto_completo", capture_eproc_texto_completo),
        ("eproc_documentos", capture_eproc_documentos),
    ]
    for name, fn in flows:
        if name in args.skip:
            logger.info("[tjsp] skipping %s", name)
            continue
        try:
            fn()
        except _FALHAS_DO_CENARIO as exc:
            logger.warning("[tjsp] %s FAILED: %s", name, exc)

    root: Path = samples_dir_for("tjsp", "cjsg").parent
    logger.info("[tjsp] done. See %s", root)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
