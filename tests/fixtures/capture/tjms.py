"""Capture cjsg, cjpg and cpopg samples for TJMS.

Run from repo root, from a residential IP (``esaj.tjms.jus.br`` does not
answer datacenter IPs). O cpopg pede o Chrome da máquina, pelo extra
``navegador`` (o reCAPTCHA da busca)::

    python -m tests.fixtures.capture.tjms
"""
import json
import logging
import tempfile
import time
from pathlib import Path

from bs4 import BeautifulSoup

import juscraper as jus
from juscraper.courts.tjms.recaptcha import MENSAGEM_DA_RECUSA

from ._esaj_cpopg import capture_cpopg_samples, cnj_ficticio, parametros_da_busca
from ._util import (
    SEM_CASCHECKED,
    build_session,
    capture_cjpg_sem_campo,
    capture_cjsg_samples,
    capture_getarquivo_nao_pdf,
    dump,
    fetch_cjpg_page1,
    make_tjsp_cjpg_params,
    samples_dir_for,
)

ESAJ_BASE = "https://esaj.tjms.jus.br/"
# O ``cd_acordao`` da primeira linha de cjsg/single_page.html, para a página do CAS de getArquivo.do.
ACORDAO_SEM_CASCHECKED = "122903"


def capture_cjpg() -> None:
    """Capture cjpg samples and the pasta behind the first sentence.

    Saves under ``tests/tjms/samples/cjpg/``: two pages of ``dano moral``,
    a search with no hits, and, for the first result of page 1, the
    ``Location`` of ``cjpg/obterArquivo.do`` (``redirecionamentos.json``)
    and the pasta digital page it leads to. The PDF itself is not saved:
    the tests only need a body starting with ``%PDF``.
    """
    dest = samples_dir_for("tjms", "cjpg")

    session = build_session()
    r1 = fetch_cjpg_page1(session, ESAJ_BASE, "dano moral")
    dump(dest / "results_normal_page_01.html", r1.content)
    time.sleep(1.5)
    r2 = session.get(f"{ESAJ_BASE}cjpg/trocarDePagina.do", params={"pagina": "2", "conversationId": ""}, timeout=60)
    r2.raise_for_status()
    dump(dest / "results_normal_page_02.html", r2.content)

    time.sleep(1.5)
    session = build_session()
    r_none = session.get(
        f"{ESAJ_BASE}cjpg/pesquisar.do",
        params=make_tjsp_cjpg_params("juscraper_probe_zero_hits_xyzqwe"),
        timeout=60,
    )
    r_none.raise_for_status()
    dump(dest / "no_results.html", r_none.content)

    link = BeautifulSoup(r1.content, "html.parser").find("a", {"style": "vertical-align: top"})
    if link is None or not link.get("name"):
        raise RuntimeError("cjpg: primeira sentença sem atributo name")
    cd_processo, cd_foro, nm_alias, cd_documento = str(link["name"]).split("-")
    time.sleep(1.5)
    resposta = session.get(
        f"{ESAJ_BASE}cjpg/obterArquivo.do",
        params={"cdProcesso": cd_processo, "cdForo": cd_foro, "nmAlias": nm_alias, "cdDocumento": cd_documento},
        allow_redirects=False,
        timeout=60,
    )
    if resposta.status_code != 302:
        raise RuntimeError(f"obterArquivo.do: esperava 302, veio {resposta.status_code}")
    local = resposta.headers["Location"]
    time.sleep(1.5)
    dump(dest / f"pasta_{cd_documento}.html", session.get(local, timeout=60).content)
    dump(dest / "redirecionamentos.json", json.dumps({f"sentenca_{cd_documento}": local}, indent=1).encode())


def capture_cjpg_sentenca_sem_bens() -> None:
    """Grava ``cjpg/sentenca_nao_foram_encontrados.html``: sentenças que citam "não foram encontrados".

    A frase é um dos marcadores de busca sem resultado. Em 26/11/2026, a busca
    trouxe "Resultados 1 a 10 de 2303", e a contagem dava 0 porque lia o
    texto das sentenças.
    """
    conteudo = fetch_cjpg_page1(build_session(), ESAJ_BASE, '"não foram encontrados bens"').content
    if "não foram encontrados" not in BeautifulSoup(conteudo, "html.parser").get_text():
        # Sem a frase, o sample deixaria de exercitar o caso.
        raise RuntimeError("cjpg sentenca_nao_foram_encontrados: frase ausente na 1a página; troque a busca")
    dump(samples_dir_for("tjms", "cjpg") / "sentenca_nao_foram_encontrados.html", conteudo)


def capture_cjpg_single_page() -> None:
    """Grava ``cjpg/single_page.html``: busca cujos resultados cabem numa página de 10.

    Em 26/11/2026, "machine learning" trouxe 2 sentenças ("Resultados 1 a 2
    de 2"). Confere pelas linhas da página, e não por ``cjpg_n_results``.
    """
    conteudo = fetch_cjpg_page1(build_session(), ESAJ_BASE, "machine learning").content
    linhas = BeautifulSoup(conteudo, "html.parser").select("#divDadosResultado tr.fundocinza1")
    if not 0 < len(linhas) < 10:
        # Com 10 linhas pode haver página 2, e o sample deixaria de exercitar o caso.
        raise RuntimeError(f"cjpg single_page: {len(linhas)} linhas na 1a página; troque a busca")
    dump(samples_dir_for("tjms", "cjpg") / "single_page.html", conteudo)


# Sentença do cjpg de "alimentos" (07/12/2026) cujo PDF tem 27 KB: cd_processo, cd_foro, nm_alias e cd_documento.
SENTENCA_PDF = ("1400011G00000", "40", "PG5MS", "158861040")


def capture_sentenca_pdf() -> None:
    """Save the PDF that ``getPDF.do`` serves for :data:`SENTENCA_PDF` as ``sentenca/getpdf.pdf``.

    A real eSAJ PDF for the tests of the PDF header check
    (``juscraper.core.download.tem_cabecalho_pdf``); chosen small on purpose.
    """
    cd_processo, cd_foro, nm_alias, cd_documento = SENTENCA_PDF
    with tempfile.TemporaryDirectory() as pasta:
        caminho = jus.scraper("tjms").baixar_sentenca(cd_processo, cd_foro, cd_documento, nm_alias, diretorio=pasta)
        dump(samples_dir_for("tjms", "sentenca") / "getpdf.pdf", Path(caminho).read_bytes())


# Processo cível com documentos públicos, que a busca abre direto (22/12/2026).
CPOPG_CNJ = "0805675-94.2020.8.12.0002"


def capture_cpopg() -> None:
    """Grava os samples do cpopg (ver :func:`~._esaj_cpopg.capture_cpopg_samples`) e o da recusa do reCAPTCHA."""
    capture_cpopg_samples("tjms", CPOPG_CNJ, cnj_ficticio(9999999, 2024, "12", "0001"), sem_observacoes=True)
    capture_cpopg_recaptcha_recusado()


def capture_cpopg_recaptcha_recusado() -> None:
    """Grava ``cpopg/search_recaptcha_recusado.html``: a busca com token inválido e ``uuidCaptcha`` válido.

    O portal volta à página da consulta, com HTTP 200 e o aviso da recusa
    (:data:`~juscraper.courts.tjms.recaptcha.MENSAGEM_DA_RECUSA`), o mesmo do
    token de nota baixa.
    """
    scraper = jus.scraper("tjms")
    with scraper._captcha_da_busca_cpopg() as captcha:  # noqa: SLF001 (a captura pede só o uuidCaptcha)
        uuid = captcha.uuid()
    parametros = parametros_da_busca(CPOPG_CNJ) | {"recaptcha_response_token": "token-invalido", "uuidCaptcha": uuid}
    time.sleep(1.5)
    resposta = scraper.session.get(f"{ESAJ_BASE}cpopg5/search.do", params=parametros, timeout=60)
    resposta.raise_for_status()
    if MENSAGEM_DA_RECUSA not in resposta.text:
        raise RuntimeError("cpopg: a busca com token inválido não trouxe o aviso da recusa do reCAPTCHA")
    dump(samples_dir_for("tjms", "cpopg") / "search_recaptcha_recusado.html", resposta.content)


def main() -> None:
    """Capture cjsg, cjpg and cpopg samples for TJMS."""
    capture_cjsg_samples(
        tribunal="tjms",
        base_url="https://esaj.tjms.jus.br/",
        # Sem acento: "usucapiao predio rural" dá 0 monocráticas no TJMS e
        # "usucapião rural", 340; "usucapiao" dá 6 (16/11/2026).
        monocratica_query="usucapiao",
    )
    capture_cjpg()
    capture_cjpg_single_page()
    capture_cjpg_sentenca_sem_bens()
    capture_cjpg_sem_campo("tjms", build_session(), ESAJ_BASE)
    capture_sentenca_pdf()
    capture_getarquivo_nao_pdf("tjms", build_session(), ESAJ_BASE, ACORDAO_SEM_CASCHECKED, SEM_CASCHECKED)
    capture_cpopg()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
