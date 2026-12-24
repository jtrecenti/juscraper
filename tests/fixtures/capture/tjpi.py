"""Capture cjsg samples for TJPI.

Run from repo root::

    python -m tests.fixtures.capture.tjpi

Saves raw HTML responses under ``tests/tjpi/samples/cjsg/``. TJPI uses
a GET with query-string parameters.
``single_page`` must have no ``ul.pagination`` paginator, which is how
``_contagem`` recognizes a one-page result and returns 1.
"""
import logging

import requests

from juscraper.courts.tjpi.download import BASE_URL, build_cjsg_params
from juscraper.courts.tjpi.schemas import InputCJSGTJPI

from ._util import dump, samples_dir_for, sessao_de_captura

logger = logging.getLogger(__name__)


def _capture(session: requests.Session, dest, pesquisa: str, pagina: int, filename: str) -> None:
    params = build_cjsg_params(InputCJSGTJPI(pesquisa=pesquisa), page=pagina)
    response = session.get(BASE_URL, params=params, timeout=30)
    response.raise_for_status()
    response.encoding = "utf-8"
    dump(dest / filename, response.content)
    logger.info("[tjpi] wrote %s", filename)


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


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
