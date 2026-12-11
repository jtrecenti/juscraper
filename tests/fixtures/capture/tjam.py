"""Capture cjsg samples for TJAM.

Run from repo root::

    python -m tests.fixtures.capture.tjam
"""
import logging

from ._esaj_cpopg import capture_cpopg_samples, cnj_ficticio
from ._util import capture_cjsg_samples


def main() -> None:
    """Capture cjsg samples for TJAM."""
    capture_cjsg_samples(
        tribunal="tjam",
        base_url="https://consultasaj.tjam.jus.br/",
        monocratica_query="usucapiao predio rural",
    )
    capture_cpopg()


# Processo cível com poucas movimentações e documento público (10/12/2026).
CPOPG_CNJ = "0696361-10.2021.8.04.0001"


def capture_cpopg() -> None:
    """Grava os samples do cpopg (:func:`~._esaj_cpopg.capture_cpopg_samples`)."""
    capture_cpopg_samples(
        "tjam", CPOPG_CNJ, cnj_ficticio(9999999, 2024, "04", "0001"),
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
