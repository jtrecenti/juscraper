"""Capture cjsg samples for TJAL.

Run from repo root::

    python -m tests.fixtures.capture.tjal
"""
import logging

from ._esaj_cpopg import capture_cpopg_samples, cnj_ficticio
from ._util import capture_cjsg_samples


def main() -> None:
    """Capture cjsg samples for TJAL."""
    capture_cjsg_samples(
        tribunal="tjal",
        base_url="https://www2.tjal.jus.br/",
        # O formulário do TJAL só mostra a caixa de acórdãos, mas a busca com
        # ``tipoDecisaoSelecionados=D`` responde com a aba de monocráticas.
        monocratica_query="usucapiao predio rural",
    )
    capture_cpopg()


# Processo cível com poucas movimentações e documento público (10/12/2026).
CPOPG_CNJ = "0724078-75.2026.8.02.0001"


def capture_cpopg() -> None:
    """Grava os samples do cpopg (:func:`~._esaj_cpopg.capture_cpopg_samples`)."""
    capture_cpopg_samples(
        "tjal", CPOPG_CNJ, cnj_ficticio(9999999, 2024, "02", "0001"),
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
