"""Capture cjsg samples for TJCE.

TJCE requires TLS ``SECLEVEL=1`` (see
``src/juscraper/courts/tjce/client.py::_TJCETLSAdapter``). This script
mounts the same adapter so captures succeed end-to-end.

Run from repo root::

    python -m tests.fixtures.capture.tjce
"""
import logging

import juscraper as jus
from juscraper.courts.tjce.client import _TJCETLSAdapter

from ._esaj_cpopg import capture_cpopg_partes, capture_cpopg_samples, cnj_ficticio, com_mais_partes
from ._esaj_cposg import capture_cposg_samples
from ._util import PaginaNoLugarDoPdf, capture_cjsg_samples, capture_getarquivo_nao_pdf

# A página que ``getArquivo.do`` serve para um ``cdAcordao`` que não existe. O
# PDF de um ``cdAcordao`` real não é gravado: os testes só precisam de um corpo
# que comece com ``%PDF``.
NAO_LOCALIZADO = PaginaNoLugarDoPdf("arquivo_nao_localizado.html", "<title>Arquivo não localizado</title>".encode())
ACORDAO_INEXISTENTE = "999999999"


def main() -> None:
    """Capture cjsg samples for TJCE (uses the SECLEVEL=1 TLS adapter)."""
    capture_cjsg_samples(
        tribunal="tjce",
        base_url="https://esaj.tjce.jus.br/",
        adapters={"https://": _TJCETLSAdapter()},
        monocratica_query="usucapiao predio rural",
    )
    scraper = jus.scraper("tjce")
    capture_getarquivo_nao_pdf("tjce", scraper.session, scraper.BASE_URL, ACORDAO_INEXISTENTE, NAO_LOCALIZADO)
    capture_cpopg()
    capture_cposg_samples("tjce", CPOSG_CNJ, CPOPG_CNJ_INEXISTENTE)


# Processo cível com poucas movimentações e documento público (10/12/2026).
CPOPG_CNJ = "0050879-05.2020.8.06.0119"
CPOPG_CNJ_INEXISTENTE = cnj_ficticio(9999999, 2024, "06", "0001")
# Duas apelações com o mesmo número, que a busca do 2º grau lista (26/12/2026).
CPOSG_CNJ = "0000353-76.2005.8.06.0178"
# Processo em segredo de justiça: a busca devolve a página que pede a senha.
CPOPG_CNJ_SENHA = "0204142-84.2025.8.06.0312"

# Ação penal com 7 partes, 5 na tabela principal (16/12/2026).
CPOPG_CNJ_TODAS_AS_PARTES = "0204008-70.2023.8.06.0298"


def capture_cpopg() -> None:
    """Grava os samples do cpopg.

    Ver :func:`~._esaj_cpopg.capture_cpopg_samples` e :func:`~._esaj_cpopg.capture_cpopg_partes`.
    """
    capture_cpopg_samples("tjce", CPOPG_CNJ, CPOPG_CNJ_INEXISTENTE, cnj_senha=CPOPG_CNJ_SENHA)
    capture_cpopg_partes("tjce", CPOPG_CNJ_TODAS_AS_PARTES, "search_todas_as_partes.html", com_mais_partes)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
