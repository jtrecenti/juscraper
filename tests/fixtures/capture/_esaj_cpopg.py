"""Captura dos samples do ``cpopg`` nos tribunais da família eSAJ (TJAC, TJAL, TJAM e TJCE).

Cada tribunal grava, a partir de um processo cível de poucas movimentações e
com documento público:

- ``cpopg/search.html``: a busca pelo CNJ, que cai direto na página do
  processo. Nos quatro tribunais a página já traz todas as movimentações
  (``tabelaTodasMovimentacoes``), sem o ``carregarMovimentacoesAjax.do`` do
  TJSP, que responde HTTP 400 neles (10/12/2026);
- ``documentos/pasta_<cdDocumento>.html`` e ``documentos/redirecionamentos.json``:
  a pasta digital de cada documento público e o ``Location`` do 302 de
  ``abrirDocumentoVinculadoMovimentacao.do`` que leva a ela;
- ``cpopg/search_sem_informacoes.html``: a busca de um número sem processo;
- ``cpopg/search_pede_senha.html``, quando o tribunal tem um ``cnj_senha``: a
  busca de processo em segredo de justiça, com o número trocado.

Os nomes das partes e dos advogados saem trocados por fictícios em todos os
arquivos (:func:`pseudonimizar_cpopg`). O PDF não é gravado: os contratos só
precisam de um corpo que comece com ``%PDF``.
"""
from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from html.entities import codepoint2name

import requests
from bs4 import BeautifulSoup

import juscraper as jus
from juscraper.core.html import css_select, parse_html
from juscraper.courts._esaj.cpopg_download import _pede_senha
from juscraper.courts._esaj.cpopg_parse import _split_party_cell
from juscraper.courts._esaj.pasta import documentos_vinculados
from juscraper.courts._esaj.processo import busca_sem_informacoes
from juscraper.utils.cnj import clean_cnj, format_cnj, split_cnj

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

PAUSA = 1.5

# Nome de ente público, que fica no sample (como "Fazenda Pública do Estado de São Paulo").
_ENTE_PUBLICO = re.compile(
    r"fazenda|minist[ée]rio p[úu]blico|procuradoria|prefeitura|munic[íi]pio|defensoria|estado d[eo]", re.I,
)
# Qualificador da parte depois do nome, na tabela de partes: "(meeira)", "(menor)".
_QUALIFICADOR = re.compile(r"\s*\([^)]*\)\s*$")
# Lista de advogados das publicações: "Advogados(s): Nome (OAB 123/SP), Outro (OAB 456/SP)".
_ADVOGADO_PUBLICACAO = re.compile(r"([^,:()\n]+?) \(OAB \d+/")


def _padrao_do_nome(nome: str) -> str:
    """Regex do nome que aceita cada letra acentuada também como entidade HTML (``Jos&eacute;``)."""
    pedacos = []
    for letra in nome:
        entidade = codepoint2name.get(ord(letra)) if ord(letra) > 127 else None
        pedacos.append(
            f"(?:{re.escape(letra)}|&{entidade};|&#{ord(letra)};)" if entidade else re.escape(letra)
        )
    return "".join(pedacos)


def pseudonimizador_cpopg(html_do_processo: str) -> Callable[[str], str]:
    """Função que troca por fictícios, em qualquer página, os nomes das partes e dos representantes de um processo.

    Os nomes saem da tabela de partes da página do processo e das listas de
    advogados das publicações; nada fica fixo no script. Cada parte vira
    "Parte Ficticia N" e cada representante, "Advogado Ficticio N", sem
    distinguir maiúsculas, e a OAB vira zeros. Entes públicos e o juiz ficam.
    A mesma troca vale para as páginas de movimentações e da pasta, que citam
    os mesmos nomes.
    """
    partes: list[str] = []
    advogados: list[str] = []
    doc = parse_html(html_do_processo)
    for tabela in css_select(doc, "table#tableTodasPartes, table#tablePartesPrincipais"):
        for linha in tabela.iter("tr"):
            celulas = list(linha.iter("td"))
            if len(celulas) >= 2:
                nome, representantes = _split_party_cell(celulas[1])
                partes.append(nome)
                advogados.extend(representantes)
    advogados.extend(nome.strip() for nome in _ADVOGADO_PUBLICACAO.findall(html_do_processo))
    trocas: dict[str, str] = {}
    for nomes, rotulo in ((partes, "Parte Ficticia"), (advogados, "Advogado Ficticio")):
        for nome in dict.fromkeys(nomes):
            if nome and not _ENTE_PUBLICO.search(nome) and nome.lower() not in map(str.lower, trocas):
                falso = f"{rotulo} {len({v for v in trocas.values() if v.startswith(rotulo)}) + 1}"
                trocas[nome] = falso
                # "Fulana de Tal (meeira)" na tabela, "FULANA DE TAL" no texto das movimentações.
                sem_qualificador = _QUALIFICADOR.sub("", nome)
                if sem_qualificador and sem_qualificador != nome:
                    trocas.setdefault(sem_qualificador, falso)

    def pseudonimizar(html: str) -> str:
        # O nome mais longo primeiro: "Fulano de Tal" não pode quebrar "Fulano de Tal Junior".
        for real in sorted(trocas, key=len, reverse=True):
            html = re.sub(_padrao_do_nome(real), trocas[real], html, flags=re.IGNORECASE)
        html = _ADVOGADO_PUBLICACAO.sub(lambda m: f"{trocas.get(m.group(1).strip(), m.group(1))} (OAB 000000/", html)
        return re.sub(r"\(OAB \d+/", "(OAB 000000/", html)

    return pseudonimizar


def pseudonimizar_cpopg(html: str) -> str:
    """Troca por fictícios os nomes das partes e dos representantes da página de um processo.

    Ver :func:`pseudonimizador_cpopg`.
    """
    return pseudonimizador_cpopg(html)(html)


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


def _get(session: requests.Session, url: str, **kwargs: object) -> requests.Response:
    time.sleep(PAUSA)
    resposta = session.get(url, timeout=60, **kwargs)  # type: ignore[arg-type]
    if resposta.status_code not in (200, 302):
        raise RuntimeError(f"{url}: HTTP {resposta.status_code}")
    return resposta


def capture_cpopg_samples(tribunal: str, cnj: str, cnj_inexistente: str, cnj_senha: str | None = None) -> None:
    """Grava os samples do ``cpopg`` de ``tribunal`` (ver o módulo).

    Raises:
        RuntimeError: A busca de ``cnj`` não cai na página do processo, o
            processo não tem documento público, ou ``cnj_inexistente`` não
            responde "Não existem informações disponíveis"; nada é gravado
            dessa etapa.
    """
    scraper = jus.scraper(tribunal)
    base = scraper.BASE_URL
    dest = samples_dir_for(tribunal, "cpopg")
    session = scraper.session

    busca = _get(session, f"{base}cpopg/search.do", params=parametros_da_busca(cnj))
    codigo = re.search(r"processo\.codigo=([A-Za-z0-9]+)", busca.text)
    if 'id="numeroProcesso"' not in busca.text or codigo is None:
        raise RuntimeError(f"[{tribunal}] a busca de {cnj} não caiu na página do processo")
    pseudonimizar = pseudonimizador_cpopg(busca.text)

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

    dump(dest / "search.html", pseudonimizar(busca.text).encode("utf-8"))
    documentos = samples_dir_for(tribunal, "documentos")
    for cd_documento, pasta in pastas.items():
        dump(documentos / f"pasta_{cd_documento}.html", pseudonimizar(pasta).encode("utf-8"))
    dump(documentos / "redirecionamentos.json", json.dumps(redirecionamentos, indent=1).encode())
    logger.info("[%s] cpopg %s: %s documentos públicos", tribunal, cnj, len(publicos))

    # Numa sessão nova: a busca logo depois de outra, na mesma, pode cair no
    # aviso de consultas simultâneas.
    inexistente = _get(
        jus.scraper(tribunal).session, f"{base}cpopg/search.do", params=parametros_da_busca(cnj_inexistente),
    )
    if not busca_sem_informacoes(parse_html(inexistente.text)):
        raise RuntimeError(f"[{tribunal}] {cnj_inexistente}: esperava 'Não existem informações disponíveis'")
    dump(dest / "search_sem_informacoes.html", inexistente.content)

    if cnj_senha is not None:
        capture_busca_pede_senha(tribunal, cnj_senha)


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
    scraper = jus.scraper(tribunal)
    base = scraper.BASE_URL
    busca = _get(scraper.session, f"{base}cpopg/search.do", params=parametros_da_busca(cnj))
    soup = BeautifulSoup(busca.text, "html.parser")
    links = list(soup.select("#listagemDeProcessos a.linkProcesso"))
    if len(links) != 1:
        raise RuntimeError(f"[{tribunal}] {cnj}: esperava uma lista com um processo, veio {len(links)}")
    show = _get(scraper.session, requests.compat.urljoin(base, str(links[0]["href"]))).text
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
    dump(dest / "search_pede_senha.html", anonimizar(busca.text).encode("utf-8"))
    dump(dest / "show_pede_senha.html", anonimizar(show).encode("utf-8"))
