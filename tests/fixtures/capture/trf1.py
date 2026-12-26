"""Captura samples do ``cpopg`` e do ``cposg`` do TRF1 contra a API real.

Rodar a partir da raiz do repositório, com o extra ``tls`` (o 2º grau fica
atrás do Cloudflare e só responde a TLS de navegador)::

    uv run --extra tls python -m tests.fixtures.capture.trf1 [cpopg] [cposg] [vinculos]

Sem argumento, captura tudo.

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

O ``vinculos`` grava só a busca e o ``/dados`` do cenário ``derivado`` em
``cpopg/``. Quem captura o ``cpopg``, que apaga os JSON da pasta, captura os
dois.

O sample de peça (``cpopg_pecas/documento.pdf``) é o PDF do primeiro
documento do cenário ``paginado`` do ``cpopg``, gravado quando o ``cpopg`` é
capturado.
"""
from __future__ import annotations

import logging
import sys

import juscraper as jus
from juscraper.courts._pje_api.download import baixar_dados_do_numero
from juscraper.courts.trf1.client import APLICACAO_1G, APLICACAO_2G, TRF1Scraper
from tests.fixtures.capture._pje_api import capturar_endpoint, capturar_peca, gravador
from tests.fixtures.capture._pseudonimizar import REPO_ROOT, lote_pseudonimizado

logger = logging.getLogger("juscraper.capture.trf1")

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
# Embargos à execução fiscal cujo ``numeroProcessoReferencia`` é o da execução (1007839-60.2020.4.01.3600).
DERIVADO_CNJ = "1014683-55.2022.4.01.3600"
APLICACOES = {"cpopg": APLICACAO_1G, "cposg": APLICACAO_2G}


def capturar_derivado(scraper: TRF1Scraper) -> None:
    """Grava ``derivado_busca.json`` e ``derivado_dados.json``.

    Raises:
        RuntimeError: O processo não aponta mais outro em ``numeroProcessoReferencia``.
    """
    with lote_pseudonimizado():
        request_fn = gravador(scraper, "derivado", SAMPLES / "cpopg", logger)
        (bruto,) = baixar_dados_do_numero(request_fn, APLICACAO_1G, DERIVADO_CNJ, sleep_time=3)
        if bruto["dados"]["result"]["numeroProcessoReferencia"] in (None, DERIVADO_CNJ):
            raise RuntimeError(f"[trf1] {DERIVADO_CNJ} não aponta outro processo; escolha outro CNJ")


def main(capturas: list[str]) -> None:
    """Captura os samples do TRF1 das ``capturas`` pedidas (``cpopg``, ``cposg``, ``vinculos``)."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    scraper = jus.scraper("trf1", sleep_time=0.5)
    brutos = {
        endpoint: capturar_endpoint(scraper, APLICACOES[endpoint], CENARIOS[endpoint], SAMPLES / endpoint, logger)
        for endpoint in capturas if endpoint in CENARIOS
    }
    if {"cpopg", "vinculos"} & set(capturas):
        capturar_derivado(scraper)
    if "cpopg" not in brutos:
        return

    capturar_peca(scraper, APLICACAO_1G, brutos["cpopg"]["paginado"], SAMPLES / "cpopg_pecas" / "documento.pdf", logger)


if __name__ == "__main__":
    main(sys.argv[1:] or list(CENARIOS))
