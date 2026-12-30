"""Captura os samples das notícias do STF, com quatro pedidos pelo caminho do raspador.

Da raiz do repositório::

    python -m tests.fixtures.capture.stf_noticias

Grava em ``listar_noticias/`` o corpo da API como veio: as notícias de 29 a
31/12/2008 em duas páginas de 10 (``results_normal_page_01.json`` e
``_02.json``), as de 31/12/2021, com a agenda sem texto (``single_page.json``),
e o ano 2000, sem nenhuma (``no_results.json``). Os nomes são os que o próprio
STF publicou. O total de cada busca, que só vem no cabeçalho, sai no log.
"""
import logging
from unittest.mock import patch

import requests

from juscraper.courts.stf import noticias
from juscraper.courts.stf.client import STFScraper

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

BUSCAS: dict[tuple[str, str], list[str]] = {
    ("29/12/2008", "31/12/2008"): ["results_normal_page_01.json", "results_normal_page_02.json"],
    ("31/12/2021", "31/12/2021"): ["single_page.json"],
    ("01/01/2000", "31/12/2000"): ["no_results.json"],
}


def main() -> None:
    """Captura as três buscas."""
    stf = STFScraper()
    corpos: list[bytes] = []
    ler = noticias.ler_resposta

    def guardar(resposta: requests.Response) -> dict:
        corpos.append(resposta.content)
        logger.info("[stf] total %s: %s", resposta.headers.get("X-WP-Total"), resposta.url)
        return ler(resposta)

    with patch.object(noticias, "POR_PAGINA", 10), patch.object(noticias, "ler_resposta", guardar):
        for inicio, fim in BUSCAS:
            stf.listar_noticias(data_publicacao_inicio=inicio, data_publicacao_fim=fim)
    destino = samples_dir_for("stf", "listar_noticias")
    for nome, corpo in zip([nome for nomes in BUSCAS.values() for nome in nomes], corpos, strict=True):
        dump(destino / nome, corpo)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
