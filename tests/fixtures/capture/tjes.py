"""Capture cjsg/cjpg samples for TJES.

Run from repo root::

    python -m tests.fixtures.capture.tjes              # todos os cenários
    python -m tests.fixtures.capture.tjes monocratica  # só o do core pje2g_mono
"""
import logging
import sys

import requests

from juscraper.courts.tjes.download import BASE_URL, _build_params
from juscraper.courts.tjes.parse import CJPG_CORE
from juscraper.courts.tjes.schemas import InputCJPGTJES, InputCJSGTJES

from ._util import dump, samples_dir_for, sessao_de_captura

logger = logging.getLogger(__name__)


def _capture(
    session: requests.Session, dest, inp: InputCJSGTJES | InputCJPGTJES, pagina: int, filename: str
) -> None:
    core = inp.core if isinstance(inp, InputCJSGTJES) else CJPG_CORE
    params = _build_params(inp, pagina, core)
    response = session.get(f"{BASE_URL}/search", params=params, timeout=30)
    response.raise_for_status()
    dump(dest / filename, response.content)
    logger.info("[tjes] wrote %s/%s", dest.name, filename)


def _capture_monocratica(session: requests.Session) -> None:
    inp = InputCJSGTJES(pesquisa="dano moral", core="pje2g_mono")
    _capture(session, samples_dir_for("tjes", "cjsg"), inp, 1, "results_pje2g_mono_page_01.json")


def main() -> None:
    """Capture cjsg and cjpg JSON samples for TJES."""
    argumentos = sys.argv[1:]
    if argumentos not in ([], ["monocratica"]):
        sys.exit(f"uso: python -m tests.fixtures.capture.tjes [monocratica], não {' '.join(argumentos)!r}")
    session = sessao_de_captura()
    if argumentos:
        _capture_monocratica(session)
        return

    cjsg_dest = samples_dir_for("tjes", "cjsg")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="dano moral"), 1, "results_normal_page_01.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="dano moral"), 2, "results_normal_page_02.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="mandado de seguranca"), 1, "single_page.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="juscraper_probe_zero_hits_xyzqwe"), 1, "no_results.json")
    _capture_monocratica(session)

    cjpg_dest = samples_dir_for("tjes", "cjpg")
    _capture(session, cjpg_dest, InputCJPGTJES(pesquisa="obrigacao de fazer"), 1, "results_normal_page_01.json")
    _capture(session, cjpg_dest, InputCJPGTJES(pesquisa="juscraper_probe_zero_hits_xyzqwe"), 1, "no_results.json")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
