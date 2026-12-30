"""Capture cjsg samples for TJPI.

Run from repo root::

    python -m tests.fixtures.capture.tjpi

Saves raw HTML responses under ``tests/tjpi/samples/cjsg/``. TJPI uses
a GET with query-string parameters.
``single_page`` must have no ``ul.pagination`` paginator, which is how
``_contagem`` recognizes a one-page result and returns 1. The pages that
``baixar_acordaos`` saves go to ``documento_*.html``, uncut, with a search that
lists only acórdãos::

    python -m tests.fixtures.capture.tjpi --documentos

``--opcoes`` grava só ``opcoes.html``, a busca vazia de onde o raspador lê as
listas de opções do formulário.
"""
import logging
import sys
import time
from typing import Any

import requests

from juscraper.courts.tjpi.acordao import url_do_documento
from juscraper.courts.tjpi.download import BASE_URL, TERMO_DO_CATALOGO, build_cjsg_params
from juscraper.courts.tjpi.schemas import InputCJSGTJPI

from ._util import dump, samples_dir_for, sessao_de_captura

logger = logging.getLogger(__name__)

#: As páginas gravadas: arquivo -> (``id_documento``, status HTTP que o portal devolve), em 25/12/2026.
DOCUMENTOS = {
    # Um dos acórdãos de ``acordaos.html``.
    "documento_acordao.html": ("33715097", 200),
    "documento_terminativa.html": ("38286140", 200),
    # A página de erro, que é a resposta ao id que o portal não conhece.
    "documento_inexistente.html": ("999999999", 404),
}


def _capture(session: requests.Session, dest, pesquisa: str, pagina: int, filename: str, **filtros: Any) -> None:
    params = build_cjsg_params(InputCJSGTJPI(pesquisa=pesquisa, **filtros), page=pagina)
    response = session.get(BASE_URL, params=params, timeout=30)
    response.raise_for_status()
    response.encoding = "utf-8"
    dump(dest / filename, response.content)
    logger.info("[tjpi] wrote %s", filename)


def capturar_documentos(session: requests.Session, dest) -> None:
    """Grava uma busca só de acórdãos e as páginas de :data:`DOCUMENTOS`, sem corte."""
    _capture(
        session, dest, "usucapiao extraordinario", 1, "acordaos.html", tipo="Acórdão",
        data_publicacao_inicio="2026-06-01", data_publicacao_fim="2026-06-30",
    )
    for filename, (id_documento, status) in DOCUMENTOS.items():
        time.sleep(2)
        response = session.get(url_do_documento(id_documento), timeout=60)
        if response.status_code != status:
            raise RuntimeError(f"[tjpi] {filename}: HTTP {response.status_code}, e não {status}")
        dump(dest / filename, response.content)
        logger.info("[tjpi] wrote %s (bytes=%s)", filename, len(response.content))


def main() -> None:
    """Capture cjsg HTML samples for TJPI."""
    dest = samples_dir_for("tjpi", "cjsg")
    session = sessao_de_captura()

    _capture(session, dest, "dano moral", 1, "results_normal_page_01.html")
    _capture(session, dest, "dano moral", 2, "results_normal_page_02.html")
    _capture(session, dest, "mandado de seguranca usucapiao extraordinario", 1, "single_page.html")
    _capture(session, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.html")
    # A página além do total responde com o aviso de busca vazia ("Sem resultados para:").
    _capture(session, dest, "dano moral", 10**6, "alem_do_total.html")
    _capture(session, dest, TERMO_DO_CATALOGO, 1, "opcoes.html")
    capturar_documentos(session, dest)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if "--documentos" in sys.argv[1:]:
        capturar_documentos(sessao_de_captura(), samples_dir_for("tjpi", "cjsg"))
    elif "--opcoes" in sys.argv[1:]:
        _capture(sessao_de_captura(), samples_dir_for("tjpi", "cjsg"), TERMO_DO_CATALOGO, 1, "opcoes.html")
    else:
        main()
