"""Capture cjsg/cjpg samples for TJES.

Run from repo root::

    python -m tests.fixtures.capture.tjes              # todos os cenários
    python -m tests.fixtures.capture.tjes monocratica  # só o do core pje2g_mono
    python -m tests.fixtures.capture.tjes turma_recursal  # só os do core turma_recursal_legado
"""
import logging
import sys

import requests

from juscraper.courts.tjes.download import BASE_URL, _build_params
from juscraper.courts.tjes.parse import CJPG_CORE
from juscraper.courts.tjes.schemas import InputCJPGTJES, InputCJSGTJES

from ._pseudonimizar import lote_pseudonimizado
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


def _capture_turma_recursal(session: requests.Session) -> None:
    # O portal manda ``num_processo`` sem os zeros à esquerda, e na ordem decrescente
    # os números curtos vêm primeiro. Em 18/12/2026, a página 5 trazia números de 16 e
    # 17 dígitos, um deles com o dígito verificador errado na fonte.
    inp = InputCJSGTJES(pesquisa="recurso", core="turma_recursal_legado", ordenacao="num_processo desc")
    # "Habitacional" é da COHAB (Companhia Habitacional do Espírito Santo) e de um
    # conjunto habitacional, que o extrator toma por nome de pessoa.
    with lote_pseudonimizado(ignorar=("Habitacional",)):
        _capture(session, samples_dir_for("tjes", "cjsg"), inp, 5, "results_turma_recursal_numeros_curtos.json")


def main() -> None:
    """Capture cjsg and cjpg JSON samples for TJES."""
    argumentos = sys.argv[1:]
    cenarios = {"monocratica": _capture_monocratica, "turma_recursal": _capture_turma_recursal}
    if len(argumentos) > 1 or (argumentos and argumentos[0] not in cenarios):
        sys.exit(f"uso: python -m tests.fixtures.capture.tjes [{'|'.join(cenarios)}], não {' '.join(argumentos)!r}")
    session = sessao_de_captura()
    if argumentos:
        cenarios[argumentos[0]](session)
        return

    cjsg_dest = samples_dir_for("tjes", "cjsg")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="dano moral"), 1, "results_normal_page_01.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="dano moral"), 2, "results_normal_page_02.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="mandado de seguranca"), 1, "single_page.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="juscraper_probe_zero_hits_xyzqwe"), 1, "no_results.json")
    _capture_monocratica(session)
    _capture_turma_recursal(session)

    cjpg_dest = samples_dir_for("tjes", "cjpg")
    _capture(session, cjpg_dest, InputCJPGTJES(pesquisa="obrigacao de fazer"), 1, "results_normal_page_01.json")
    _capture(session, cjpg_dest, InputCJPGTJES(pesquisa="juscraper_probe_zero_hits_xyzqwe"), 1, "no_results.json")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
