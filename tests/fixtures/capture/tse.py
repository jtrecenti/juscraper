"""Capture catalog and full-text (inteiro teor) samples for TSE.

Run from repo root::

    python -m tests.fixtures.capture.tse

``python -m tests.fixtures.capture.tse catalogos`` captures only the catalogs;
``python -m tests.fixtures.capture.tse cjsg`` only the search, which opens the
local Chrome to mint the hCaptcha tokens (extra ``navegador`` and a screen);
file names after ``cjsg`` capture only those scenarios.
The full-text service refuses requests less than ~10 s apart, so the script
waits between them; the ``excesso_requisicoes`` scenario is two requests in a
row on purpose.
"""
import logging
import sys
import time
from typing import Any

import requests

import juscraper as jus
from juscraper.core.token_no_navegador import ChromeDoCaptcha
from juscraper.courts.tse.client import HCAPTCHA_DO_TSE
from juscraper.courts.tse.download import (
    CABECALHOS_DA_BUSCA,
    CATALOGO_BODY,
    CATALOGOS,
    EXCESSO_DE_REQUISICOES,
    INTERVALO_BUSCA,
    INTERVALO_INTEIRO_TEOR,
    MAX_RESULTADOS,
    build_cjsg_payload,
    busca_url,
    catalogo_url,
    extrair_pdf,
    inteiro_teor_url,
)
from juscraper.courts.tse.schemas import InputCJSGTSE

from ._util import dump, samples_dir_for

logger = logging.getLogger("tests.fixtures.capture.tse")

# Um TRE, o de catálogos menores, para o contrato de ``tribunal=``. O catálogo
# de normas é o mesmo arquivo em todos os tribunais e não é regravado.
TRE = "tre-ac"
CATALOGOS_TRE = ("classes", "relatorias", "eleicoes")

# (cenario, codigoDecisao, se a resposta traz o PDF). Códigos citados em
# páginas públicas dos TREs.
INTEIRO_TEOR = (
    ("pdf_puro.bin", "2972172", True),
    ("envelope_multipart.bin", "3522031", True),
    ("codigo_inexistente.txt", "1", False),
)


def capturar_catalogos(session: requests.Session) -> None:
    """Capture the catalogs of the TSE and of one TRE."""
    for tribunal, pasta, catalogos in (("tse", "catalogos", CATALOGOS), (TRE, f"catalogos_{TRE}", CATALOGOS_TRE)):
        for catalogo in catalogos:
            response = session.post(catalogo_url(catalogo, tribunal), json=CATALOGO_BODY, timeout=60)
            response.raise_for_status()
            dump(samples_dir_for("tse", pasta) / f"{catalogo}.json", response.content)
            logger.info("wrote %s/%s.json (%d bytes)", pasta, catalogo, len(response.content))


def capturar_inteiro_teor(session: requests.Session) -> None:
    """Capture the full-text response formats.

    Cada resposta é conferida antes de gravar: com PDF nos dois primeiros
    cenários, sem PDF e sem "Excesso de requisições" no do código que não
    existe. Senão, o script para e o sample fica como está.
    """
    dest = samples_dir_for("tse", "inteiro_teor")
    for filename, codigo, com_pdf in INTEIRO_TEOR:
        response = session.get(inteiro_teor_url(codigo), timeout=120)
        response.raise_for_status()
        inicio = response.content[:300].decode("utf-8", "replace")
        if (extrair_pdf(response.content) is not None) != com_pdf or EXCESSO_DE_REQUISICOES in inicio:
            raise SystemExit(f"[tse] {filename}: resposta inesperada ({inicio[:80]!r}); {filename} não foi regravado.")
        dump(dest / filename, response.content)
        logger.info("wrote inteiro_teor/%s (%s)", filename, response.headers.get("Content-Type"))
        time.sleep(INTERVALO_INTEIRO_TEOR + 2)

    # Dois pedidos seguidos: o segundo volta "Excesso de requisições".
    session.get(inteiro_teor_url(INTEIRO_TEOR[0][1]), timeout=120)
    response = session.get(inteiro_teor_url(INTEIRO_TEOR[1][1]), timeout=120)
    inicio = response.content[:300].decode("utf-8", "replace")
    if EXCESSO_DE_REQUISICOES not in inicio:
        raise SystemExit("[tse] o segundo pedido seguido não foi recusado; excesso_requisicoes.txt não foi regravado.")
    dump(dest / "excesso_requisicoes.txt", response.content)
    logger.info("wrote inteiro_teor/excesso_requisicoes.txt: %r", inicio[:80])


# Páginas pequenas: cada decisão traz ementa e decisão inteiras.
TAMANHO_DA_AMOSTRA = 3
# Busca de 2024 (estável) com mais de uma página.
NORMAL: dict[str, Any] = {
    "pesquisa": "propaganda antecipada",
    "data_julgamento_inicio": "01/01/2024",
    "data_julgamento_fim": "31/12/2024",
}

CLASSE_SEM_TERMO = "classe_sem_termo.json"

# (arquivo, filtros, página 1-based, conferência do JSON). O ``total`` confere
# o cenário antes de gravar: senão, o script para e o sample fica como está.
CENARIOS_CJSG = (
    ("results_normal_page_01.json", NORMAL, 1, lambda d: d["totalRegistros"] > 2 * TAMANHO_DA_AMOSTRA),
    ("results_normal_page_02.json", NORMAL, 2, lambda d: d["totalRegistros"] > 2 * TAMANHO_DA_AMOSTRA),
    (
        "single_page.json",
        {"pesquisa": "outdoor", "data_julgamento_inicio": "01/03/2024", "data_julgamento_fim": "10/03/2024"},
        1,
        lambda d: 0 < d["totalRegistros"] <= TAMANHO_DA_AMOSTRA,
    ),
    ("no_results.json", {"pesquisa": "juscraper_probe_zero_hits_xyzqwe"}, 1, lambda d: d["totalRegistros"] == 0),
    (
        "tre_sp.json",
        {"pesquisa": "abuso de poder", "tribunal": "tre-sp", "tipo_decisao": ["Acórdão", "Decisão monocrática"]},
        1,
        lambda d: {item["siglaTribunalJE"] for item in d["content"]} == {"TRE-SP"},
    ),
    # Sem termo, pela classe, que o portal guarda com mais de uma sigla; as três são as do catálogo.
    (
        CLASSE_SEM_TERMO,
        {
            "pesquisa": "",
            "classe": ["CTA", "CTA_", "CtaEl"],
            "data_julgamento_inicio": "25/08/2020",
            "data_julgamento_fim": "25/08/2020",
        },
        1,
        lambda d: {item["siglaClasse"] for item in d["content"]} == {"CTA", "CtaEl"},
    ),
    # Decisões de antes do número único: sem ``numeroUnicoFormatado``.
    (
        "decisoes_antigas.json",
        {"pesquisa": "propaganda", "data_julgamento_inicio": "01/01/1995", "data_julgamento_fim": "31/12/1996"},
        1,
        lambda d: any(not item.get("numeroUnicoFormatado") for item in d["content"]),
    ),
    # A página logo depois dos primeiros 10.000 resultados.
    (
        "limite_paginacao.json",
        {"pesquisa": "eleitoral", "tribunal": "tres"},
        MAX_RESULTADOS // TAMANHO_DA_AMOSTRA + 2,
        lambda d: "Limite de paginação" in (d.get("mensagem") or ""),
    ),
)


def capturar_cjsg(session: requests.Session, arquivos: list[str]) -> None:
    """Capture the search scenarios (only ``arquivos``, if given), each page with a fresh token from the Chrome."""
    if desconhecidos := set(arquivos) - {filename for filename, *_ in CENARIOS_CJSG}:
        raise SystemExit(f"[tse] cenário desconhecido: {sorted(desconhecidos)}")
    dest = samples_dir_for("tse", "cjsg")
    with ChromeDoCaptcha(HCAPTCHA_DO_TSE) as chrome:
        for filename, filtros, pagina, confere in CENARIOS_CJSG:
            if arquivos and filename not in arquivos:
                continue
            inp = InputCJSGTSE(tamanho_pagina=TAMANHO_DA_AMOSTRA, **filtros)
            payload = build_cjsg_payload(inp, pagina - 1, chrome.token())
            response = session.post(busca_url(inp.tribunal), json=payload, headers=CABECALHOS_DA_BUSCA, timeout=120)
            response.raise_for_status()
            if not confere(response.json()):
                raise SystemExit(f"[tse] {filename}: resposta inesperada ({response.text[:200]!r}); não foi regravado.")
            dump(dest / filename, response.content)
            logger.info("wrote cjsg/%s", filename)
            time.sleep(INTERVALO_BUSCA)
    if arquivos:
        return
    # Token que o hCaptcha não emitiu: a recusa da API.
    inp = InputCJSGTSE(tamanho_pagina=TAMANHO_DA_AMOSTRA, **NORMAL)
    response = session.post(
        busca_url("tse"), json=build_cjsg_payload(inp, 0, "token-invalido"), headers=CABECALHOS_DA_BUSCA, timeout=60
    )
    if "antirrobô" not in (response.json().get("mensagem") or ""):
        raise SystemExit(f"[tse] falha_antirrobo.json: resposta inesperada ({response.text[:200]!r}).")
    dump(dest / "falha_antirrobo.json", response.content)
    logger.info("wrote cjsg/falha_antirrobo.json")


def main() -> None:
    """Capture the catalogs and, unless ``catalogos`` is given, the full-text formats; ``cjsg``, only the search."""
    logging.basicConfig(level=logging.INFO, format="[tse] %(message)s")
    # A sessão do raspador, para capturar com os cabeçalhos que ele manda.
    session = jus.scraper("tse").session
    if sys.argv[1:2] != ["cjsg"] and sys.argv[1:] not in ([], ["catalogos"]):
        raise SystemExit("uso: python -m tests.fixtures.capture.tse [catalogos | cjsg [arquivo ...]]")
    if sys.argv[1:2] == ["cjsg"]:
        capturar_cjsg(session, sys.argv[2:])
        return
    capturar_catalogos(session)
    if not sys.argv[1:]:
        capturar_inteiro_teor(session)


if __name__ == "__main__":
    main()
