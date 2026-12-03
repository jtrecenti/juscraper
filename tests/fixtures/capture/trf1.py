"""Captura samples do ``cpopg`` do TRF1 contra a API real.

Rodar a partir da raiz do repositório::

    uv run python -m tests.fixtures.capture.trf1

Passa pelos helpers de produção em :mod:`juscraper.courts._pje_api.download`
(``baixar_processo``, ``baixar_documento``) com um ``request_fn`` que grava
cada resposta crua. Se a API mudar de forma, a captura quebra antes de os
samples ficarem velhos.

Arquivos gravados em ``tests/trf1/samples/cpopg/``, um por requisição, com os
nomes que ``tests/fixtures/capture/_pje_api.py`` define (os mesmos do TRF3):

* ``<cenario>_busca.json``: envelope de ``/v1/processos?numeroProcesso=...``;
* ``<cenario>_dados.json``: envelope de ``/v1/processos/<id>/dados``;
* ``<cenario>_<recurso>_page_<n>.json``: página ``n`` (0-based, o valor do
  parâmetro ``page``) de cada recurso paginado.

O sample de peça (``cpopg_pecas/documento.pdf``) é o PDF do primeiro
documento do cenário ``paginado``.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import juscraper as jus
from juscraper.courts._pje_api.download import baixar_documento, baixar_processo, buscar_processo
from juscraper.courts.trf1.client import APLICACAO_1G
from tests.fixtures.capture._pje_api import gravador

logger = logging.getLogger("juscraper.capture.trf1")

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLES = REPO_ROOT / "tests" / "trf1" / "samples"

# Cenários: (nome do cenário, CNJ formatado).
# - paginado: JEF de Feira de Santana com movimentações em várias páginas.
# - normal: procedimento comum de Goiás, arquivado.
# - sem_resultado: CNJ que a busca não acha.
CENARIOS: list[tuple[str, str]] = [
    ("paginado", "1003063-27.2023.4.01.3304"),
    ("normal", "1008828-35.2021.4.01.3502"),
    ("sem_resultado", "0000000-00.2099.4.01.0000"),
]


def main() -> None:
    """Captura os samples do TRF1."""
    logging.basicConfig(level=logging.INFO, format="[trf1] %(message)s")
    scraper = jus.scraper("trf1", sleep_time=0.5)
    dest = SAMPLES / "cpopg"
    dest.mkdir(parents=True, exist_ok=True)
    for antigo in dest.glob("*.json"):
        antigo.unlink()
    brutos: dict[str, Any] = {}
    for cenario, cnj in CENARIOS:
        logger.info("cpopg/%s: %s", cenario, cnj)
        request_fn = gravador(scraper, cenario, dest, logger)
        if cenario == "sem_resultado":
            if buscar_processo(request_fn, APLICACAO_1G, cnj)["result"]:
                raise RuntimeError(f"[trf1] {cnj} deveria não ter resultado")
            continue
        bruto = baixar_processo(request_fn, APLICACAO_1G, cnj)
        if bruto is None:
            raise RuntimeError(f"[trf1] {cnj} sem resultado; escolha outro CNJ")
        brutos[cenario] = bruto
        for recurso in ("movimentacoes", "documentos", "poloAtivo", "poloPassivo"):
            info = bruto[recurso][0]["pageInfo"] if bruto[recurso] else "falhou"
            logger.info("  %s: %s", recurso, info)

    paginado = brutos["paginado"]
    id_documento = paginado["documentos"][0]["result"][0]["id"]
    request_fn = scraper._request_with_retry  # noqa: SLF001 (retry do raspador, como em _gravador)
    pdf = baixar_documento(request_fn, APLICACAO_1G, id_documento, paginado["busca"]["idProcesso"])
    pecas = SAMPLES / "cpopg_pecas"
    pecas.mkdir(parents=True, exist_ok=True)
    (pecas / "documento.pdf").write_bytes(pdf)
    logger.info("cpopg_pecas/documento.pdf (%d bytes)", len(pdf))


if __name__ == "__main__":
    main()
