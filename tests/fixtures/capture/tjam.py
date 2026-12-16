"""Capture cjsg samples for TJAM.

Run from repo root::

    python -m tests.fixtures.capture.tjam
"""
import logging

from ._esaj_cpopg import capture_cpopg_partes, capture_cpopg_samples, cnj_ficticio, com_mais_partes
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

# Processo cível com 3 partes, 2 na tabela principal (16/12/2026).
CPOPG_CNJ_TODAS_AS_PARTES = "0635055-50.2015.8.04.0001"


def capture_cpopg() -> None:
    """Grava os samples do cpopg.

    Ver :func:`~._esaj_cpopg.capture_cpopg_samples` e :func:`~._esaj_cpopg.capture_cpopg_partes`.
    """
    capture_cpopg_samples(
        "tjam", CPOPG_CNJ, cnj_ficticio(9999999, 2024, "04", "0001"),
    )
    capture_cpopg_partes("tjam", CPOPG_CNJ_TODAS_AS_PARTES, "search_todas_as_partes.html", com_mais_partes)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
