"""Capture listar_comunicacoes samples for ComunicaCNJ.

Run from repo root::

    python -m tests.fixtures.capture.comunica_cnj               # os quatro cenarios da listagem
    python -m tests.fixtures.capture.comunica_cnj conferencia   # so os da conferencia de paginas
    python -m tests.fixtures.capture.comunica_cnj opcoes        # so a lista de siglas

This script exercises ``ComunicaCNJScraper.listar_comunicacoes`` against
the real CNJ public Comunicacoes Processuais API and dumps the raw JSON
responses into ``tests/comunica_cnj/samples/listar_comunicacoes/`` for
use by the offline contract tests.

Cenarios capturados:

    results_normal_page_01.json   — multi-pagina, pagina 1: ``itens_por_pagina``
                                    items.
    results_normal_page_02.json   — multi-pagina, pagina 2: items residuais
                                    (forca break em ``client.py``).
    single_page.json              — busca cujos hits cabem em uma unica pagina
                                    (count <= itens_por_pagina).
    no_results.json               — ``items == []`` e ``count == 0``.
    single_page_page_02.json      — pagina 2 da busca de ``single_page.json``,
                                    alem do total: ``count`` 40 e ``items == []``.
    erro_api.json                 — corpo de erro da API (``status: error``,
                                    sem ``count`` nem ``items``), da pagina
                                    distante alem dos 10000 resultados da
                                    contagem (HTTP 500).
    opcoes.json                   — as instituicoes por estado, com a sigla que
                                    ``siglaTribunal`` filtra (``/tribunal``).

A querystring e construida por
``juscraper.aggregators.comunica_cnj.download.build_listar_comunicacoes_params`` —
a mesma funcao que ``client.py:listar_comunicacoes`` chama em producao.
``build_params`` aqui so monta o schema de entrada a partir dos filtros;
capture e contrato compartilham a mesma fonte de verdade.
"""
from __future__ import annotations

import contextlib
import json
import logging
import sys
from pathlib import Path
from typing import Any

import requests

from juscraper.aggregators.comunica_cnj.download import (
    BASE_URL,
    DEFAULT_HEADERS,
    TRIBUNAIS_URL,
    build_listar_comunicacoes_params,
)
from juscraper.aggregators.comunica_cnj.schemas import InputListarComunicacoesComunicaCNJ
from tests.fixtures.capture._util import dump, samples_dir_for

logger = logging.getLogger(__name__)


def build_params(pagina: int, **filtros: Any) -> dict[str, Any]:
    """A querystring do builder de produção para a ``pagina`` da busca com ``filtros``."""
    return build_listar_comunicacoes_params(InputListarComunicacoesComunicaCNJ(**filtros), pagina)


def _capture(
    session: requests.Session,
    params: dict[str, Any],
    dest: Path,
    filename: str,
) -> dict[str, Any]:
    response = session.get(BASE_URL, params=params, timeout=60)
    response.raise_for_status()
    body: dict[str, Any] = response.json()
    dump(
        dest / filename,
        json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8"),
    )
    n_items = len(body.get("items") or body.get("itens") or [])
    logger.info("[comunica_cnj] wrote %s (%s items, count=%s)", filename, n_items, body.get('count'))
    return body


def _capture_conferencia(session: requests.Session, dest: Path) -> None:
    """Respostas da conferencia de paginas: a vazia alem do total e o corpo de erro (:func:`capture_erro_api`)."""
    params_vazia = build_params(
        pesquisa="embargos infringentes",
        pagina=2,
        itens_por_pagina=100,
        data_disponibilizacao_inicio="2024-06-03",
        data_disponibilizacao_fim="2024-06-03",
    )
    _capture(session, params_vazia, dest, "single_page_page_02.json")
    capture_erro_api(session, dest)


def capture_erro_api(session: requests.Session, dest: Path) -> None:
    """Grava ``erro_api.json``, o corpo de erro da API (``status: error``).

    A API para o ``count`` em 10000. Medido em 28/11/2026: as paginas logo
    depois dos 10000 resultados (a 101 de 100 itens) respondem quando pedidas
    em sequencia, e o salto direto para uma distante, como a 150, responde o
    corpo de erro ("O sistema esta muito ocupado"). Ele vem com HTTP 500
    (28/11 e 21/12/2026), e a captura exige esse status, e nao 200; o
    contrato o serve com 200, a pagina de erro que a conferencia do tipo da
    resposta precisa recusar.

    Raises:
        SystemExit: Status diferente de 500, ou HTTP 500 sem o corpo de erro;
            ``erro_api.json`` nao e gravado.
    """
    params_erro = build_params(pesquisa="resolucao", pagina=150, itens_por_pagina=100)
    response = session.get(BASE_URL, params=params_erro, timeout=60)
    body = None
    if response.status_code == 500:
        with contextlib.suppress(ValueError):
            body = response.json()
    if not isinstance(body, dict) or body.get("status") != "error":
        raise SystemExit(
            f"[comunica_cnj] esperava o corpo de erro com HTTP 500, veio HTTP {response.status_code}: "
            f"{response.text[:200]!r}; erro_api.json nao foi gravado"
        )
    dump(dest / "erro_api.json", json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8"))
    logger.info("[comunica_cnj] wrote erro_api.json (HTTP %s)", response.status_code)


def _capture_opcoes(session: requests.Session, dest: Path) -> None:
    """Grava ``opcoes.json``, a lista de siglas do site, como veio."""
    response = session.get(TRIBUNAIS_URL, timeout=60)
    response.raise_for_status()
    dump(dest / "opcoes.json", response.content)
    logger.info("[comunica_cnj] wrote opcoes.json")


def main() -> None:
    """Capture the samples from the live ComunicaCNJ API.

    Sequencia intencional: a busca multi-pagina usa um termo bem comum
    (``"resolucao"``) com ``itens_por_pagina=10`` para garantir que a
    pagina 2 traga itens residuais < 10 (forca break do loop). O
    ``single_page`` filtra por intervalo de data estreito + termo raro.
    """
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    dest = samples_dir_for("comunica_cnj", endpoint="listar_comunicacoes")

    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    if sys.argv[1:] == ["conferencia"]:
        _capture_conferencia(session, dest)
        return
    if sys.argv[1:] == ["opcoes"]:
        _capture_opcoes(session, dest)
        return

    # 1) Multi-page (page 1): termo comum + itens_por_pagina=10.
    #    "resolucao" aparece em milhares de comunicacoes do CNJ; a primeira
    #    pagina volta exatos 10 items.
    params_p1 = build_params(
        pesquisa="resolucao",
        pagina=1,
        itens_por_pagina=10,
    )
    body_p1 = _capture(session, params_p1, dest, "results_normal_page_01.json")
    items_p1 = body_p1.get("items") or body_p1.get("itens") or []
    if len(items_p1) < 10:
        raise SystemExit(
            f"[comunica_cnj] page 1 returned {len(items_p1)} items, expected 10. "
            "Cannot capture page 2 deterministically."
        )

    # 2) Multi-page (page 2): mesma query, paginacao deterministica.
    params_p2 = build_params(
        pesquisa="resolucao",
        pagina=2,
        itens_por_pagina=10,
    )
    _capture(session, params_p2, dest, "results_normal_page_02.json")

    # 3) Single-page: termo + intervalo de data estreito que cabe em
    #    uma unica pagina. "embargos infringentes" + 1 dia historico
    #    geralmente devolve poucos itens.
    params_sp = build_params(
        pesquisa="embargos infringentes",
        pagina=1,
        itens_por_pagina=100,
        data_disponibilizacao_inicio="2024-06-03",
        data_disponibilizacao_fim="2024-06-03",
    )
    _capture(session, params_sp, dest, "single_page.json")

    # 4) No-results: termo que nao deve aparecer (slug improvavel).
    params_nr = build_params(
        pesquisa="juscraper_probe_zero_hits_xyzqwe",
        pagina=1,
        itens_por_pagina=100,
    )
    _capture(session, params_nr, dest, "no_results.json")

    _capture_conferencia(session, dest)
    _capture_opcoes(session, dest)

    logger.info("[comunica_cnj] all samples written to %s", dest)


if __name__ == "__main__":
    main()
