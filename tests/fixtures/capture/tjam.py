"""Capture cjsg, cpopg and acórdão samples for TJAM.

Run from repo root::

    python -m tests.fixtures.capture.tjam
"""
import logging

from ._esaj_cpopg import capture_cpopg_partes, capture_cpopg_samples, cnj_ficticio, com_mais_partes
from ._util import CasoDeAcordao, capture_acordao_samples, capture_cjsg_samples

# Consulta de 2º grau em ``cposgcr/``: ``cposg/open.do`` responde 503 e
# ``cposg5/open.do`` leva ao login do portal (sonda de 15/12/2026). Casos:
# - apelacao: julgada em 26/05/2025; o acórdão (documento 28) vem depois de
#   um documento que pede a senha do processo (26).
# - sem_informacoes: número fora da consulta pública.
# - modal_incidentes: a busca cai no modal com a apelação e dois incidentes;
#   julgada em 26/05/2025, acórdão no documento 74 da apelação. Um dos 8
#   processos com modal sondados em 17/12/2026 (#1103), todos aceitos pela
#   pseudonimização sem opções.
# - monocratica_e_acordao: monocráticas de 17/03/2020 e de 29/03/2022, a segunda
#   com a data de julgamento da primeira no cjsg, e acórdãos entre as duas (#1341).
ACORDAO_CASOS = [
    CasoDeAcordao("apelacao", "0696361-10.2021.8.04.0001", "26/05/2025"),
    CasoDeAcordao("sem_informacoes", "0700000-00.2026.8.04.0001", "01/01/2026"),
    CasoDeAcordao("modal_incidentes", "0627605-27.2013.8.04.0001", "26/05/2025"),
    CasoDeAcordao(
        "monocratica_e_acordao", "4002717-65.2019.8.04.0000", "17/03/2020",
        data_publicacao="29/03/2022", tipo_decisao="monocratica",
    ),
    CasoDeAcordao("monocratica_e_acordao", "4002717-65.2019.8.04.0000", "17/03/2020"),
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
