"""Capture cjsg samples for TJCE.

TJCE requires TLS ``SECLEVEL=1`` (see
``src/juscraper/courts/tjce/cjsg_download.py::_TJCETLSAdapter``). This script
mounts the same adapter so captures succeed end-to-end.

Run from repo root::

    python -m tests.fixtures.capture.tjce
"""
import logging

import juscraper as jus
from juscraper.courts.tjce.cjsg_download import _TJCETLSAdapter

from ._esaj_cpopg import capture_cpopg_partes, capture_cpopg_samples, cnj_ficticio, com_mais_partes
from ._util import capture_cjsg_samples, dump, samples_dir_for

logger = logging.getLogger(__name__)

# Título da página que ``getArquivo.do`` serve para um ``cdAcordao`` que não existe.
ARQUIVO_NAO_LOCALIZADO = "<title>Arquivo não localizado</title>".encode()


def main() -> None:
    """Capture cjsg samples for TJCE (uses the SECLEVEL=1 TLS adapter)."""
    capture_cjsg_samples(
        tribunal="tjce",
        base_url="https://esaj.tjce.jus.br/",
        adapters={"https://": _TJCETLSAdapter()},
        monocratica_query="usucapiao predio rural",
    )
    capture_acordao_samples()
    capture_cpopg()


def capture_acordao_samples() -> None:
    """Capture the page ``cjsg/getArquivo.do`` serves for an unknown ``cdAcordao``.

    The PDF of a real ``cdAcordao`` is not saved: the tests only need a body
    starting with ``%PDF``.

    Raises:
        RuntimeError: A resposta não é a página "Arquivo não localizado"; nada
            é gravado.
    """
    scraper = jus.scraper("tjce")
    resposta = scraper.session.get(
        f"{scraper.BASE_URL}cjsg/getArquivo.do", params={"cdAcordao": "999999999", "cdForo": "0"}, timeout=60
    )
    if resposta.status_code != 200 or ARQUIVO_NAO_LOCALIZADO not in resposta.content:
        raise RuntimeError(
            f"[tjce] esperava a página 'Arquivo não localizado' em getArquivo.do, veio HTTP {resposta.status_code} "
            f"({resposta.headers.get('Content-Type')!r}) sem ela; nada foi gravado"
        )
    dump(samples_dir_for("tjce", "acordao") / "arquivo_nao_localizado.html", resposta.content)
    logger.info("[tjce] wrote arquivo_nao_localizado.html (bytes=%s)", len(resposta.content))


# Processo cível com poucas movimentações e documento público (10/12/2026).
CPOPG_CNJ = "0050879-05.2020.8.06.0119"
# Processo em segredo de justiça: a busca devolve a página que pede a senha.
CPOPG_CNJ_SENHA = "0204142-84.2025.8.06.0312"

# Ação penal com 7 partes, 5 na tabela principal (16/12/2026).
CPOPG_CNJ_TODAS_AS_PARTES = "0204008-70.2023.8.06.0298"


def capture_cpopg() -> None:
    """Grava os samples do cpopg.

    Ver :func:`~._esaj_cpopg.capture_cpopg_samples` e :func:`~._esaj_cpopg.capture_cpopg_partes`.
    """
    capture_cpopg_samples(
        "tjce", CPOPG_CNJ, cnj_ficticio(9999999, 2024, "06", "0001"), cnj_senha=CPOPG_CNJ_SENHA,
    )
    capture_cpopg_partes("tjce", CPOPG_CNJ_TODAS_AS_PARTES, "search_todas_as_partes.html", com_mais_partes)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
