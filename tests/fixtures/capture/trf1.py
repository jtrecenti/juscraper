"""Captura samples do ``cpopg`` e do ``cposg`` do TRF1 contra a API real.

Rodar a partir da raiz do repositório, com o extra ``tls`` (o 2º grau fica
atrás do Cloudflare e só responde a TLS de navegador)::

    uv run --extra tls python -m tests.fixtures.capture.trf1 [cpopg] [cposg]

Sem argumento, captura os dois endpoints.

Passa pelos helpers de produção em :mod:`juscraper.courts._pje_api.download`
(``baixar_processo``, ``baixar_documento``) com um ``request_fn`` que grava
cada resposta crua. Se a API mudar de forma, a captura quebra antes de os
samples ficarem velhos.

Arquivos gravados em ``tests/trf1/samples/<endpoint>/``, um por requisição,
com os nomes que ``tests/fixtures/capture/_pje_api.py`` define (os mesmos do
TRF3):

* ``<cenario>_busca.json``: envelope de ``/v1/processos?numeroProcesso=...``;
* ``<cenario>_dados.json``: envelope de ``/v1/processos/<id>/dados``;
* ``<cenario>_<recurso>_page_<n>.json``: página ``n`` (0-based, o valor do
  parâmetro ``page``) de cada recurso paginado.

O sample de peça (``cpopg_pecas/documento.pdf``) é o PDF do primeiro
documento do cenário ``paginado`` do ``cpopg``, gravado quando o ``cpopg`` é
capturado.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import juscraper as jus
from juscraper.courts._pje_api.download import baixar_documento
from juscraper.courts.trf1.client import APLICACAO_1G, APLICACAO_2G
from tests.fixtures.capture._pje_api import capturar_endpoint

logger = logging.getLogger("juscraper.capture.trf1")

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLES = REPO_ROOT / "tests" / "trf1" / "samples"

# Cenários de cada endpoint: (nome do cenário, CNJ formatado).
# cpopg:
# - paginado: JEF de Feira de Santana com movimentações em várias páginas.
# - normal: procedimento comum de Goiás, arquivado.
# - sem_resultado: CNJ que a busca não acha.
# cposg:
# - normal: a apelação do ``normal`` do cpopg, com movimentações em 3 páginas.
# - pagina_unica: agravo de instrumento com todos os recursos numa página só.
# - sem_resultado: o JEF do ``paginado`` do cpopg, sem recurso no tribunal
#   (o recurso do JEF vai à turma recursal, fora do 2º grau).
CENARIOS: dict[str, list[tuple[str, str]]] = {
    "cpopg": [
        ("paginado", "1003063-27.2023.4.01.3304"),
        ("normal", "1008828-35.2021.4.01.3502"),
        ("sem_resultado", "0000000-00.2099.4.01.0000"),
    ],
    "cposg": [
        ("normal", "1008828-35.2021.4.01.3502"),
        ("pagina_unica", "1045907-05.2026.4.01.0000"),
        ("sem_resultado", "1003063-27.2023.4.01.3304"),
    ],
}
APLICACOES = {"cpopg": APLICACAO_1G, "cposg": APLICACAO_2G}


def main(endpoints: list[str]) -> None:
    """Captura os samples do TRF1 dos ``endpoints`` pedidos (``cpopg``, ``cposg``)."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    scraper = jus.scraper("trf1", sleep_time=0.5)
    brutos = {
        endpoint: capturar_endpoint(scraper, APLICACOES[endpoint], CENARIOS[endpoint], SAMPLES / endpoint, logger)
        for endpoint in endpoints
    }
    if "cpopg" not in brutos:
        return

    paginado = brutos["cpopg"]["paginado"]
    id_documento = paginado["documentos"][0]["result"][0]["id"]
    request_fn = scraper._request_with_retry  # noqa: SLF001 (retry do raspador, como em gravador)
    pdf = baixar_documento(request_fn, APLICACAO_1G, id_documento, paginado["busca"]["idProcesso"])
    pecas = SAMPLES / "cpopg_pecas"
    pecas.mkdir(parents=True, exist_ok=True)
    (pecas / "documento.pdf").write_bytes(pdf)
    logger.info("cpopg_pecas/documento.pdf (%d bytes)", len(pdf))


if __name__ == "__main__":
    main(sys.argv[1:] or list(CENARIOS))
