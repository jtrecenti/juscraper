"""Capture cjsg/cjpg samples for TJES.

Run from repo root::

    python -m tests.fixtures.capture.tjes
"""
import logging

import requests

from juscraper.courts.tjes.download import BASE_URL, CJPG_CORE, DEFAULT_CORE, _build_params
from juscraper.courts.tjes.schemas import InputCJPGTJES, InputCJSGTJES

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)


def _capture(session: requests.Session, dest, pesquisa: str, pagina: int, filename: str, *, cjpg: bool) -> None:
    inp = InputCJPGTJES(pesquisa=pesquisa) if cjpg else InputCJSGTJES(pesquisa=pesquisa)
    params = _build_params(inp, pagina, CJPG_CORE if cjpg else DEFAULT_CORE)
    response = session.get(f"{BASE_URL}/search", params=params, timeout=30)
    response.raise_for_status()
    dump(dest / filename, response.content)
    logger.info("[tjes] wrote %s/%s", dest.name, filename)


def main() -> None:
    """Capture cjsg and cjpg JSON samples for TJES."""
    session = requests.Session()
    session.headers.update({"User-Agent": "juscraper/0.1 (https://github.com/jtrecenti/juscraper)"})

    cjsg_dest = samples_dir_for("tjes", "cjsg")
    _capture(session, cjsg_dest, "dano moral", 1, "results_normal_page_01.json", cjpg=False)
    _capture(session, cjsg_dest, "dano moral", 2, "results_normal_page_02.json", cjpg=False)
    _capture(session, cjsg_dest, "mandado de seguranca", 1, "single_page.json", cjpg=False)
    _capture(session, cjsg_dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json", cjpg=False)

    cjpg_dest = samples_dir_for("tjes", "cjpg")
    _capture(session, cjpg_dest, "obrigacao de fazer", 1, "results_normal_page_01.json", cjpg=True)
    _capture(session, cjpg_dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json", cjpg=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
