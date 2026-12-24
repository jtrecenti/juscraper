"""Captura dos samples do ``cpopg`` nos tribunais da família eSAJ (TJAC, TJAL, TJAM, TJCE e TJMS).

Cada tribunal grava, a partir de um processo cível de poucas movimentações e
com documento público:

- ``cpopg/search.html``: a busca pelo CNJ, que cai direto na página do
  processo. Nos cinco tribunais a página já traz todas as movimentações
  (``tabelaTodasMovimentacoes``), sem o ``carregarMovimentacoesAjax.do`` do
  TJSP, que responde HTTP 400 neles (10/12/2026);
- ``documentos/pasta_<cdDocumento>.html`` e ``documentos/redirecionamentos.json``:
  a pasta digital de cada documento público e o ``Location`` do 302 de
  ``abrirDocumentoVinculadoMovimentacao.do`` que leva a ela;
- ``cpopg/search_sem_informacoes.html``: a busca de um número sem processo;
- ``cpopg/search_pede_senha.html``, quando o tribunal tem um ``cnj_senha``: a
  busca de processo em segredo de justiça, com o número trocado.

Para os testes da tabela ``partes``, :func:`capture_cpopg_partes` grava a
página de um processo escolhido pelo que ela traz (a lista completa de partes,
a marca "Réu Preso"), sem as movimentações.

Os nomes das partes e dos advogados saem trocados por fictícios em todos os
arquivos do processo (:func:`~tests.fixtures.capture._pseudonimizar.lote_pseudonimizado`).
O PDF não é gravado: os contratos só precisam de um corpo que comece com ``%PDF``.

No TJMS, a busca fica em ``cpopg5/`` e leva o token do reCAPTCHA, gerado no
Chrome da máquina como no raspador (extra ``navegador`` e uma tela); o token e
o ``uuidCaptcha`` saem dos samples trocados por :data:`TOKEN_FICTICIO` e
:data:`UUID_FICTICIO`.
"""
from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import requests
from bs4 import BeautifulSoup

import juscraper as jus
from juscraper.common.cnj import clean_cnj, format_cnj, split_cnj
from juscraper.core.html import HtmlElement, css_first, parse_html
from juscraper.core.token_no_navegador import TokenNoNavegadorMixin
from juscraper.courts._esaj.cpopg import EsajCpopgScraper
from juscraper.courts._esaj.cpopg_download import _pede_senha
from juscraper.courts._esaj.cpopg_parse import _party_rows
from juscraper.courts._esaj.pasta import documentos_vinculados
from juscraper.courts._esaj.processo import busca_sem_informacoes
from juscraper.courts._esaj.recaptcha import RecaptchaDoCpopg

from ._pseudonimizar import lote_pseudonimizado
from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

PAUSA = 1.5

# O que fica nos samples no lugar do token do reCAPTCHA e do ``uuidCaptcha`` da sessão (TJMS).
TOKEN_FICTICIO = "TOKEN-FICTICIO"
UUID_FICTICIO = "sajcaptcha_ficticio"


def parametros_da_busca(cnj: str) -> dict[str, str]:
    """Os parâmetros de ``cpopg/search.do`` para ``cnj``, como os do raspador."""
    limpo = clean_cnj(cnj)
    partes = split_cnj(limpo)
    return {
        "conversationId": "",
        "cbPesquisa": "NUMPROC",
        "numeroDigitoAnoUnificado": f"{partes['num']}-{partes['dv']}.{partes['ano']}",
        "foroNumeroUnificado": partes["orgao"],
        "dadosConsulta.valorConsultaNuUnificado": format_cnj(limpo),
        "dadosConsulta.valorConsulta": "",
        "dadosConsulta.tipoNuProcesso": "UNIFICADO",
    }


def _get(
    session: requests.Session, url: str, *, params: dict[str, str] | None = None, allow_redirects: bool = True,
) -> requests.Response:
    time.sleep(PAUSA)
    resposta = session.get(url, params=params, timeout=60, allow_redirects=allow_redirects)
    if resposta.status_code not in (200, 302):
        raise RuntimeError(f"{url}: HTTP {resposta.status_code}")
    return resposta


class _Busca:
    """A busca do ``cpopg`` de um raspador, com os campos do reCAPTCHA quando o tribunal o tem."""

    def __init__(self, scraper: EsajCpopgScraper, captcha: RecaptchaDoCpopg | None) -> None:
        self.scraper = scraper
        self.captcha = captcha
        self.campos: dict[str, str] = {}

    def rota(self, pagina: str) -> str:
        """``<url_cpopg><pagina>``."""
        return f"{self.scraper.url_cpopg}{pagina}"

    def buscar(self, session: requests.Session, cnj: str) -> requests.Response:
        """A busca de ``cnj`` em ``session``; com reCAPTCHA, com um token novo."""
        parametros = parametros_da_busca(cnj)
        if self.captcha is not None:
            self.campos = self.captcha.campos(session)
            parametros |= self.campos
        return _get(session, self.rota("search.do"), params=parametros)

    def sem_captcha(self, html: str) -> str:
        """``html`` com o token e o ``uuidCaptcha`` da última busca trocados pelos fictícios."""
        trocas = {"recaptcha_response_token": TOKEN_FICTICIO, "uuidCaptcha": UUID_FICTICIO}
        for campo, valor in self.campos.items():
            if valor:  # o token vazio da busca recusada não tem o que trocar
                html = html.replace(valor, trocas[campo])
        return html

    def corpo_sem_captcha(self, resposta: requests.Response) -> bytes:
        """O corpo de ``resposta`` como veio, ou, com reCAPTCHA, em UTF-8 com :meth:`sem_captcha`."""
        return self.sem_captcha(resposta.text).encode("utf-8") if self.campos else resposta.content


@contextmanager
def busca_do_cpopg(tribunal: str) -> Iterator[_Busca]:
    """A :class:`_Busca` do raspador de ``tribunal``, com o CAPTCHA do download; no TJMS, o Chrome fecha na saída."""
    scraper = jus.scraper(tribunal)
    try:
        yield _Busca(scraper, scraper._captcha_do_cpopg())  # noqa: SLF001 - o CAPTCHA do download, o mesmo do lote
    finally:
        if isinstance(scraper, TokenNoNavegadorMixin):
            scraper.close()


def capture_cpopg_samples(tribunal: str, cnj: str, cnj_inexistente: str, cnj_senha: str | None = None) -> None:
    """Grava os samples do ``cpopg`` de ``tribunal`` (ver o módulo).

    Raises:
        RuntimeError: A busca de ``cnj`` não cai na página do processo, o
            processo não tem documento público, ou ``cnj_inexistente`` não
            responde "Não existem informações disponíveis"; nada é gravado
            dessa etapa.
    """
    with busca_do_cpopg(tribunal) as busca_do_tribunal:
        _capture_cpopg_samples(busca_do_tribunal, tribunal, cnj, cnj_inexistente)
    if cnj_senha is not None:
        capture_busca_pede_senha(tribunal, cnj_senha)


def _capture_cpopg_samples(busca_do_tribunal: _Busca, tribunal: str, cnj: str, cnj_inexistente: str) -> None:
    base = busca_do_tribunal.scraper.BASE_URL
    dest = samples_dir_for(tribunal, "cpopg")
    session = busca_do_tribunal.scraper.session

    busca = busca_do_tribunal.buscar(session, cnj)
    codigo = re.search(r"processo\.codigo=([A-Za-z0-9]+)", busca.text)
    if 'id="numeroProcesso"' not in busca.text or codigo is None:
        raise RuntimeError(f"[{tribunal}] a busca de {cnj} não caiu na página do processo")

    if 'id="tabelaTodasMovimentacoes"' not in busca.text:
        raise RuntimeError(f"[{tribunal}] a página de {cnj} não traz a lista inteira das movimentações")
    publicos = [doc for doc in documentos_vinculados(busca.text) if doc.publico]
    if not publicos:
        raise RuntimeError(f"[{tribunal}] {cnj} não tem documento público nas movimentações")
    redirecionamentos: dict[str, str] = {}
    pastas: dict[str, str] = {}
    for documento in publicos:
        url = documento.url or ""  # o documento público sempre tem o link
        abrir = _get(session, f"{base}{url.lstrip('/')}", allow_redirects=False)
        if abrir.status_code != 302:
            raise RuntimeError(f"[{tribunal}] {documento.url}: esperava 302, veio {abrir.status_code}")
        local = requests.compat.urljoin(base, abrir.headers["Location"])
        redirecionamentos[f"movimentacao_{documento.cd_documento}"] = local
        pastas[documento.cd_documento] = _get(session, local).text

    documentos = samples_dir_for(tribunal, "documentos")
    # As pastas citam os nomes da tabela de partes de search.html.
    with lote_pseudonimizado():
        dump(dest / "search.html", busca_do_tribunal.sem_captcha(busca.text).encode("utf-8"))
        for cd_documento, pasta in pastas.items():
            dump(documentos / f"pasta_{cd_documento}.html", pasta.encode("utf-8"))
    dump(documentos / "redirecionamentos.json", json.dumps(redirecionamentos, indent=1).encode())
    logger.info("[%s] cpopg %s: %s documentos públicos", tribunal, cnj, len(publicos))

    # Numa sessão nova: a busca logo depois de outra, na mesma, pode cair no
    # aviso de consultas simultâneas.
    inexistente = busca_do_tribunal.buscar(jus.scraper(tribunal).session, cnj_inexistente)
    if not busca_sem_informacoes(parse_html(inexistente.text)):
        raise RuntimeError(f"[{tribunal}] {cnj_inexistente}: esperava 'Não existem informações disponíveis'")
    dump(dest / "search_sem_informacoes.html", busca_do_tribunal.corpo_sem_captcha(inexistente))


# Corpo das tabelas de movimentações, cujo texto livre cita pessoas que não
# estão na tabela de partes (vítimas, testemunhas) e que a troca não alcança.
_CORPO_DAS_MOVIMENTACOES = re.compile(
    r'(<tbody[^>]*id="(?:tabelaTodasMovimentacoes|tabelaUltimasMovimentacoes)"[^>]*>).*?(</tbody>)', re.S,
)


def linhas_de_partes(doc: HtmlElement, tabela: str) -> int:
    """Quantas partes a ``table#<tabela>`` lista (0 sem a tabela), contadas como o parser as lê."""
    return len(_party_rows(css_first(doc, f"table#{tabela}")))


def com_mais_partes(doc: HtmlElement) -> None:
    """Recusa a página cuja lista completa de partes não tem mais linhas que a principal.

    Raises:
        RuntimeError: Sem ``tableTodasPartes`` ou com ela do tamanho da ``tablePartesPrincipais``.
    """
    principal = linhas_de_partes(doc, "tablePartesPrincipais")
    todas = linhas_de_partes(doc, "tableTodasPartes")
    if todas <= principal:
        raise RuntimeError(f"a lista completa tem {todas} partes e a principal, {principal}")


def com_reu_preso(doc: HtmlElement) -> None:
    """Recusa a página sem a marca "Réu Preso" ou sem mais partes que a tabela principal.

    Raises:
        RuntimeError: Sem ``span.reuPreso`` na lista completa, ou como em :func:`com_mais_partes`.
    """
    com_mais_partes(doc)
    if css_first(doc, "table#tableTodasPartes span.reuPreso") is None:
        raise RuntimeError("a lista completa de partes não traz a marca 'Réu Preso'")


def capture_cpopg_partes(
    tribunal: str, cnj: str, sample: str, conferir: Callable[[HtmlElement], None], codigo: str | None = None,
) -> None:
    """Grava ``cpopg/<sample>``, a página de um processo para os testes das tabelas do ``cpopg``.

    A página é a da busca pelo CNJ, como em :func:`capture_cpopg_samples`, ou,
    com ``codigo``, a do ``processo.codigo`` (``show.do``), quando a busca do
    número lista mais de um processo (a ação penal e a execução da pena), com
    os nomes trocados (``dump`` passa por ``_pseudonimizar``) e sem as linhas
    das movimentações, que citam pessoas fora da tabela de partes. ``conferir``
    recebe a página e levanta ``RuntimeError`` quando ela não traz o que o
    sample precisa (:func:`com_mais_partes`, :func:`com_reu_preso`).

    Raises:
        RuntimeError: A busca não cai na página do processo, ``conferir``
            recusa a página, ou sobra no sample uma palavra de nome trocado;
            nada é gravado.
    """
    with busca_do_cpopg(tribunal) as busca_do_tribunal:
        session = busca_do_tribunal.scraper.session
        busca = busca_do_tribunal.buscar(session, cnj)
        if codigo is not None:
            busca = _get(session, busca_do_tribunal.rota("show.do"), params={"processo.codigo": codigo})
    if 'id="numeroProcesso"' not in busca.text:
        raise RuntimeError(f"[{tribunal}] a busca de {cnj} não caiu na página do processo")
    doc = parse_html(busca.text)
    try:
        conferir(doc)
        html = _CORPO_DAS_MOVIMENTACOES.sub(r"\1\2", busca_do_tribunal.sem_captcha(busca.text))
        dump(samples_dir_for(tribunal, "cpopg") / sample, html.encode("utf-8"))
    except RuntimeError as erro:
        raise RuntimeError(f"[{tribunal}] {cnj}: {erro}") from erro
    logger.info("[%s] cpopg %s (%s) → saved", tribunal, sample, cnj)


def cnj_ficticio(sequencial: int, ano: int, tribunal: str, orgao: str) -> str:
    """CNJ da Justiça Estadual com o dígito verificador certo (resolução 65 do CNJ)."""
    dv = 98 - int(f"{sequencial:07d}{ano}8{tribunal}{orgao}00") % 97
    return f"{sequencial:07d}-{dv:02d}.{ano}.8.{tribunal}.{orgao}"


def capture_busca_pede_senha(tribunal: str, cnj: str) -> None:
    """Grava a busca de um processo cujo ``show.do`` pede a senha, e esse ``show.do``.

    No TJCE (10/12/2026), a busca lista o processo, com classe, assunto e
    vara, e o ``show.do`` devolve a página do processo sem os dados dele, só
    com o pedido da senha. Grava ``cpopg/search_pede_senha.html`` (a lista) e
    ``cpopg/show_pede_senha.html``. O número, os códigos, a comarca, a vara,
    a data, a classe e o assunto saem trocados por fictícios.

    Raises:
        RuntimeError: A busca não trouxe uma lista com um processo, o
            ``show.do`` não pede a senha, ou algum dado real ficou no sample.
    """
    with busca_do_cpopg(tribunal) as busca_do_tribunal:
        base = busca_do_tribunal.scraper.BASE_URL
        session = busca_do_tribunal.scraper.session
        resposta = busca_do_tribunal.buscar(session, cnj)
        soup = BeautifulSoup(resposta.text, "html.parser")
        links = list(soup.select("#listagemDeProcessos a.linkProcesso"))
        if len(links) != 1:
            raise RuntimeError(f"[{tribunal}] {cnj}: esperava uma lista com um processo, veio {len(links)}")
        show = busca_do_tribunal.sem_captcha(_get(session, requests.compat.urljoin(base, str(links[0]["href"]))).text)
    busca_texto = busca_do_tribunal.sem_captcha(resposta.text)
    if not _pede_senha(show):
        raise RuntimeError(f"[{tribunal}] {cnj}: o show.do não pediu a senha do processo")

    partes = split_cnj(clean_cnj(cnj))
    ficticio = cnj_ficticio(1, 2025, partes["tribunal"], "0001")
    codigo = str(links[0]["href"]).split("processo.codigo=")[1].split("&")[0]
    trocas = {
        format_cnj(clean_cnj(cnj)): ficticio,
        parametros_da_busca(cnj)["numeroDigitoAnoUnificado"]: parametros_da_busca(ficticio)["numeroDigitoAnoUnificado"],
        clean_cnj(cnj): clean_cnj(ficticio),
        f"foroNumeroUnificado={partes['orgao']}": "foroNumeroUnificado=0001",
        codigo: "CODIGOFICTICIO",
    }
    for seletor, falso in (
        (".foroDosProcessos", "Comarca Ficticia"),
        (".classeProcesso", "Classe Ficticia"),
        (".assuntoPrincipalProcesso", "Assunto Ficticio"),
        (".dataLocalDistribuicaoProcesso", "01/01/2025 - Vara Ficticia"),
    ):
        for elemento in soup.select(f"#listagemDeProcessos {seletor}"):
            trocas[elemento.get_text(strip=True)] = falso
    # Nome da comarca solto, fora da lista (no título da vara, por exemplo).
    comarca = soup.select_one("#listagemDeProcessos .foroDosProcessos")
    if comarca is not None:
        trocas[comarca.get_text(strip=True)] = "Comarca Ficticia"

    def anonimizar(html: str) -> str:
        for real in sorted(trocas, key=len, reverse=True):
            html = html.replace(real, trocas[real])
        html = re.sub(r"processo\.foro=\d+", "processo.foro=1", html)
        if any(real in html for real in trocas):
            raise RuntimeError(f"[{tribunal}] um dado real ficou no sample da busca com senha")
        return html

    dest = samples_dir_for(tribunal, "cpopg")
    dump(dest / "search_pede_senha.html", anonimizar(busca_texto).encode("utf-8"))
    dump(dest / "show_pede_senha.html", anonimizar(show).encode("utf-8"))
