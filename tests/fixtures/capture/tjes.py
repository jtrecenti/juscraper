"""Capture cjsg/cjpg samples for TJES.

Run from repo root::

    python -m tests.fixtures.capture.tjes              # todos os cenários
    python -m tests.fixtures.capture.tjes monocratica  # só o do core pje2g_mono

O ``inteiro_teor`` das decisões monocráticas (core ``pje2g_mono``) cita as
partes, e o teste só confere que ele chega à coluna: o sample troca o texto
por ``TEXTO_OMITIDO``.
"""
import json
import logging
import sys

import requests

from juscraper.courts.tjes.download import BASE_URL, _build_params
from juscraper.courts.tjes.parse import CJPG_CORE, DEFAULT_CORE
from juscraper.courts.tjes.schemas import InputCJPGTJES, InputCJSGTJES

from ._pseudonimizar import TEXTO_OMITIDO
from ._util import dump, samples_dir_for, sessao_de_captura

logger = logging.getLogger(__name__)


def _capture(session: requests.Session, dest, pesquisa: str, pagina: int, filename: str, *, cjpg: bool) -> None:
    inp = InputCJPGTJES(pesquisa=pesquisa) if cjpg else InputCJSGTJES(pesquisa=pesquisa)
    params = _build_params(inp, pagina, CJPG_CORE if cjpg else DEFAULT_CORE)
    response = session.get(f"{BASE_URL}/search", params=params, timeout=30)
    response.raise_for_status()
    dump(dest / filename, response.content)
    logger.info("[tjes] wrote %s/%s", dest.name, filename)


def _capture_monocratica(session: requests.Session, dest) -> None:
    """Grava a página 1 do core ``pje2g_mono``, com o texto das decisões omitido."""
    inp = InputCJSGTJES(pesquisa="dano moral", core="pje2g_mono")
    params = _build_params(inp, 1, inp.core)
    response = session.get(f"{BASE_URL}/search", params=params, timeout=30)
    response.raise_for_status()
    body = response.json()
    for documento in body.get("docs", []):
        for campo in ("inteiro_teor", "inteiro_teor_html"):
            if documento.get(campo):
                documento[campo] = TEXTO_OMITIDO
    filename = "results_pje2g_mono_page_01.json"
    dump(dest / filename, json.dumps(body, ensure_ascii=False).encode("utf-8"))
    logger.info("[tjes] wrote %s/%s", dest.name, filename)


def main() -> None:
    """Capture cjsg and cjpg JSON samples for TJES."""
    session = sessao_de_captura()

    cjsg_dest = samples_dir_for("tjes", "cjsg")
    _capture_monocratica(session, cjsg_dest)
    if sys.argv[1:] == ["monocratica"]:
        return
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
