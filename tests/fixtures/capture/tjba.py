"""Capture cjsg samples for TJBA.

Run from repo root::

    python -m tests.fixtures.capture.tjba

Só as decisões inteiras, sem corte, e os documentos do ``baixar_acordaos``::

    python -m tests.fixtures.capture.tjba --inteiro-teor

Só as listas de opções dos filtros::

    python -m tests.fixtures.capture.tjba --listas
"""
import logging
import sys
import time

import requests

from juscraper.courts.tjba.acordao import INTEIRO_TEOR_URL
from juscraper.courts.tjba.download import CLASSES_QUERY, FILTER_QUERY, ORGAOS_QUERY, RELATORES_QUERY

from ._util import dump, samples_dir_for, sessao_de_captura

logger = logging.getLogger(__name__)

BASE_URL = "https://jurisprudenciaws.tjba.jus.br/graphql"


def _payload(pesquisa: str, page_number: int, items_per_page: int = 10, **filtros: object) -> dict:
    return {
        "operationName": "filter",
        "variables": {
            "decisaoFilter": {
                "assunto": pesquisa,
                "orgaos": [],
                "relatores": [],
                "classes": [],
                "dataInicial": "1980-02-01T03:00:00.000Z",
                "segundoGrau": True,
                "turmasRecursais": True,
                "tipoAcordaos": True,
                "tipoDecisoesMonocraticas": True,
                "ordenadoPor": "dataPublicacao",
                **filtros,
            },
            "pageNumber": page_number,
            "itemsPerPage": items_per_page,
        },
        "query": FILTER_QUERY,
    }


def _capture(session: requests.Session, dest, payload: dict, filename: str) -> None:
    response = session.post(BASE_URL, json=payload, timeout=60)
    response.raise_for_status()
    dump(dest / filename, response.content)
    logger.info("[tjba] wrote %s", filename)


def capturar_listas(session: requests.Session, dest) -> None:
    """As listas que o ``cjsg`` confere antes da busca; os relatores são magistrados, e os nomes ficam."""
    listas = {"relatores": RELATORES_QUERY, "orgaos": ORGAOS_QUERY, "classes": CLASSES_QUERY}
    for nome, consulta in listas.items():
        _capture(session, dest, {"query": consulta}, f"{nome}.json")
        time.sleep(1)


#: Uma decisão de cada sistema de origem (``source``): arquivo -> número do processo (24/12/2026).
DECISOES = {
    # PJe: a API só traz a ementa e o acórdão.
    "decisao_pje.json": "0087073-90.2003.8.05.0001",
    # Projudi, Turma Recursal.
    "decisao_projudi.json": "0178822-32.2019.8.05.0001",
    # SAJ: acórdão de Câmara que o portal rotula de monocrática.
    "decisao_saj.json": "0000725-61.2008.8.05.0141/50000",
    # Monocrática do PJe, sem ``hash``.
    "decisao_pje_mono.json": "8000359-92.2017.8.05.0035",
}
#: Os documentos do botão "Inteiro Teor": arquivo -> ``hash``.
DOCUMENTOS = {
    "documento_pje.html": "d564449a-8d42-3a18-aede-2112a7559e7a",
    "documento_projudi.html": "0302ca2c-71b9-3f29-bb3e-ded801720fea",
}


def capturar_inteiro_teor(session: requests.Session, dest) -> None:
    """Grava as buscas de :data:`DECISOES` e os documentos de :data:`DOCUMENTOS`, sem corte."""
    for filename, processo in DECISOES.items():
        # Sem termo, a busca traz também a monocrática do PJe.
        _capture(session, dest, _payload("", 0, numeroRecurso=processo), filename)
        time.sleep(1)
    for filename, hash_ in DOCUMENTOS.items():
        response = session.get(f"{INTEIRO_TEOR_URL}{hash_}", timeout=60)
        response.raise_for_status()
        dump(dest / filename, response.content)
        logger.info("[tjba] wrote %s (bytes=%s)", filename, len(response.content))
        time.sleep(1)


def main() -> None:
    """Capture cjsg GraphQL samples for TJBA."""
    dest = samples_dir_for("tjba", "cjsg")
    session = sessao_de_captura()
    session.headers["Content-Type"] = "application/json"

    _capture(session, dest, _payload("dano moral", 0), "results_normal_page_01.json")
    _capture(session, dest, _payload("dano moral", 1), "results_normal_page_02.json")
    _capture(session, dest, _payload("consumidor", 0), "single_page.json")
    _capture(session, dest, _payload("juscraper_probe_zero_hits_xyzqwe", 0), "no_results.json")
    # pageNumber 900 de uma busca com 65 páginas: além do total, dentro do teto de 10.000.
    _capture(session, dest, _payload("enfiteuse laudêmio", 900), "alem_do_total.json")
    capturar_listas(session, dest)
    capturar_inteiro_teor(session, dest)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if "--inteiro-teor" in sys.argv[1:]:
        capturar_inteiro_teor(sessao_de_captura(), samples_dir_for("tjba", "cjsg"))
    elif "--listas" in sys.argv[1:]:
        capturar_listas(sessao_de_captura(), samples_dir_for("tjba", "cjsg"))
    else:
        main()
