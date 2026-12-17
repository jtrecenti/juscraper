"""Capture cjsg, cpopg and acórdão samples for TJAM.

Run from repo root::

    python -m tests.fixtures.capture.tjam
"""
import logging

from ._esaj_cpopg import capture_cpopg_partes, capture_cpopg_samples, cnj_ficticio, com_mais_partes
from ._util import capture_acordao_samples, capture_cjsg_samples

# Consulta de 2º grau em ``cposgcr/``: ``cposg/open.do`` responde 503 e
# ``cposg5/open.do`` leva ao login do portal (sonda de 15/12/2026). Casos:
# - apelacao: julgada em 26/05/2025; o acórdão (documento 28) vem depois de
#   um documento que pede a senha do processo (26).
# - sem_informacoes: número fora da consulta pública.
# Falta, de propósito, o caso com o modal de incidentes: as páginas com modal
# sondadas citam no texto das movimentações nomes que a pseudonimização acusa
# como sobra, e ``capture_acordao_samples`` não repassa ``ignorar``,
# ``partes`` nem ``representantes``.
ACORDAO_CASOS = [
    ("apelacao", "0696361-10.2021.8.04.0001", "26/05/2025"),
    ("sem_informacoes", "0700000-00.2026.8.04.0001", "01/01/2026"),
]


def main() -> None:
    """Capture cjsg, cpopg and acórdão samples for TJAM."""
    capture_cjsg_samples(
        tribunal="tjam",
        base_url="https://consultasaj.tjam.jus.br/",
        monocratica_query="usucapiao predio rural",
    )
    capture_cpopg()
    capture_acordao_samples("tjam", ACORDAO_CASOS)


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
