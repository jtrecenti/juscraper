"""Capture listar_processos samples for DataJud (issue #140).

Run from repo root::

    python -m tests.fixtures.capture.datajud            # todos os cenários
    python -m tests.fixtures.capture.datajud com_movs   # só single_page_com_movs.json

This script exercises ``DatajudScraper.listar_processos`` against the
real CNJ DataJud public API and dumps the raw Elasticsearch responses
into ``tests/datajud/samples/listar_processos/`` for use by the offline
contract tests.

Cenários capturados:

    results_normal_page_01.json   — multi-página, página 1: exatamente
                                    ``tamanho_pagina`` hits.
    results_normal_page_02.json   — multi-página, página 2: ``< tamanho_pagina``
                                    hits (força break em
                                    ``client.py:_listar_processos_por_alias``).
    single_page.json              — busca cujos hits cabem em uma única página.
    no_results.json               — ``hits.hits == []``.
    single_page_com_movs.json     — o processo do ``single_page.json`` com
                                    ``mostrar_movs=True``: o ``_source`` traz
                                    ``movimentos``, cortados nas
                                    ``MOVS_NO_SAMPLE`` primeiras para o sample
                                    não crescer. Com o argumento ``com_movs``,
                                    o script captura só este cenário, lendo o
                                    CNJ do ``single_page.json`` já gravado.
    chave_invalidada_401.json     — corpo do HTTP 401 da chave pública que o
                                    CNJ invalidou (``CHAVE_INVALIDADA``).

O body Elasticsearch e construido por
``juscraper.aggregators.datajud.download.build_listar_processos_payload`` —
a mesma funcao que ``client.py:_listar_processos_por_alias`` chama em
producao. ``build_payload`` aqui so monta o schema de entrada a partir
dos filtros; capture e contrato compartilham a mesma fonte de verdade.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

import requests

from juscraper.aggregators.datajud.client import DatajudScraper
from juscraper.aggregators.datajud.download import build_listar_processos_payload
from juscraper.aggregators.datajud.paginacao import _descrever_resposta_parcial
from juscraper.aggregators.datajud.schemas import InputListarProcessosDataJud
from tests._samples import ler_sample
from tests.fixtures.capture._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

# ``JUSCRAPER_DATAJUD_API_KEY`` troca a chave padrão quando o CNJ a recusa (``chave.WIKI_DA_CHAVE``).
API_KEY = os.environ.get("JUSCRAPER_DATAJUD_API_KEY") or DatajudScraper.DEFAULT_API_KEY
BASE_API_URL = DatajudScraper.BASE_API_URL
#: Os cenários com a chave válida consultam o índice do TJSP.
ALIAS = "api_publica_tjsp"
#: Movimentações guardadas por processo em ``single_page_com_movs.json``.
MOVS_NO_SAMPLE = 3
# Chave pública que o CNJ invalidou (id ``p6Gc9YkBZuTDd2BzwPmv``), recusada com 401
# desde 09/12/2026: grava o sample do 401 mesmo depois que a chave padrão mudar.
CHAVE_INVALIDADA = "cDZHYzlZa0JadVREZDJCendQbXY6SkJlTzNjLV9TRENyQk1RdnFKZGRQdw=="


def build_payload(*, tamanho_pagina: int, search_after: list[Any] | None = None, **filtros: Any) -> dict[str, Any]:
    """O body do builder de produção para a busca com ``filtros``, com os CNJs de ``numero_processo``.

    Sem ``tribunal``, entra ``tribunal="TJSP"``: o schema exige ``tribunal`` ou ``numero_processo``, e,
    sem ``tribunal``, o número com alias; a sigla escolhe só o alias da URL, sem entrar no body.
    """
    if not filtros.get("tribunal"):
        filtros = {**filtros, "tribunal": "TJSP"}
    inp = InputListarProcessosDataJud(**filtros)
    return build_listar_processos_payload(
        inp, numero_processo=inp.numero_processo, tamanho_pagina=tamanho_pagina, search_after=search_after
    )


def _sanitize(body: dict[str, Any], max_movs: int = 0) -> dict[str, Any]:
    """Remove ``highlight`` e corta ``movimentos``/``movimentacoes`` nas ``max_movs`` primeiras.

    DataJud raramente devolve ``highlight`` em consultas sem ``query.match``
    (capturas usam ``terms``/``range``/``match``), mas mantemos a defesa.
    Os cenários com ``mostrar_movs=False`` usam ``max_movs=0``:
    ``_source.excludes`` no payload já remove as movimentações no servidor,
    e o corte é rede de segurança. O cenário com movimentações guarda só as
    primeiras, porque um processo pode ter centenas.
    """
    hits = body.get("hits", {}).get("hits") or []
    for hit in hits:
        hit.pop("highlight", None)
        source = hit.get("_source") or {}
        for chave in ("movimentos", "movimentacoes"):
            if isinstance(source.get(chave), list):
                source[chave] = source[chave][:max_movs]
    return body


def _post(session: requests.Session, alias: str, payload: dict[str, Any], chave: str) -> requests.Response:
    """A busca no ``alias`` com o cabeçalho de autenticação do DataJud."""
    headers = {"Authorization": f"APIKey {chave}", "Content-Type": "application/json"}
    return session.post(f"{BASE_API_URL}/{alias}/_search", json=payload, headers=headers, timeout=60)


def _buscar(session: requests.Session, payload: dict[str, Any], filename: str) -> dict[str, Any]:
    response = _post(session, ALIAS, payload, API_KEY)
    response.raise_for_status()
    body: dict[str, Any] = response.json()
    # Com a fila de busca cheia, o DataJud responde 200 com shards falhos e
    # ``hits`` incompleto (até vazio): gravar isso viraria sample errado.
    if parcial := _descrever_resposta_parcial(body, "o sample ficaria incompleto; tente mais tarde"):
        raise SystemExit(f"[datajud] {filename}: {parcial}")
    return body


def _gravar(dest: Path, filename: str, body: dict[str, Any]) -> None:
    dump(
        dest / filename,
        json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8"),
    )
    n_hits = len(body.get("hits", {}).get("hits") or [])
    logger.info("[datajud] wrote %s (%s hits)", filename, n_hits)


def _capture(session: requests.Session, payload: dict[str, Any], dest: Path, filename: str) -> dict[str, Any]:
    body = _sanitize(_buscar(session, payload, filename))
    _gravar(dest, filename, body)
    return body


def _capture_com_movs(session: requests.Session, dest: Path, cnj: str) -> None:
    """``single_page_com_movs.json``: o processo ``cnj`` com ``mostrar_movs=True``.

    Confere os movimentos antes de gravar: sem eles em cada hit, o sample já
    gravado fica como está.
    """
    filename = "single_page_com_movs.json"
    payload = build_payload(numero_processo=cnj, mostrar_movs=True, tamanho_pagina=1000)
    body = _buscar(session, payload, filename)
    hits = body.get("hits", {}).get("hits") or []
    if not hits or not all((hit.get("_source") or {}).get("movimentos") for hit in hits):
        raise SystemExit(f"[datajud] {cnj} voltou sem movimentos; o sample não serve ao contrato.")
    _gravar(dest, filename, _sanitize(body, MOVS_NO_SAMPLE))


def _cnj_do_single_page(dest: Path) -> str:
    body = json.loads(ler_sample(dest / "single_page.json"))
    cnj: str = body["hits"]["hits"][0]["_source"]["numeroProcesso"]
    return cnj


def capturar_chave_invalidada(session: requests.Session, dest: Path) -> None:
    """Grava o corpo do 401 da ``CHAVE_INVALIDADA``; outra resposta só avisa, sem barrar as demais capturas."""
    response = _post(session, "api_publica_tjdft", build_payload(tribunal="TJDFT", tamanho_pagina=10), CHAVE_INVALIDADA)
    if response.status_code != 401 or "has been invalidated" not in response.text:
        logger.warning("[datajud] chave_invalidada_401.json não gravado: HTTP %s, sem a chave invalidada.",
                       response.status_code)
        return
    dump(dest / "chave_invalidada_401.json", response.content)
    logger.info("[datajud] wrote chave_invalidada_401.json")


def main() -> None:
    """Capture the six samples from the live DataJud API.

    The 401 of ``CHAVE_INVALIDADA`` comes first: it needs no valid key. The
    others use ``API_KEY``; ``single_page_com_movs.json`` comes last.

    The sequence is intentional: the multi-page page-2 capture depends on
    the ``sort`` of the last hit of page 1 (``search_after``), and the
    ``single_page`` capture filters by a CNJ lifted from page 1 to keep
    the result deterministic.
    """
    modo = sys.argv[1:]
    if modo not in ([], ["com_movs"]):
        raise SystemExit("uso: python -m tests.fixtures.capture.datajud [com_movs]")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    dest = samples_dir_for("datajud", endpoint="listar_processos")

    session = requests.Session()
    if modo == ["com_movs"]:
        _capture_com_movs(session, dest, _cnj_do_single_page(dest))
        return
    capturar_chave_invalidada(session, dest)

    # 1) Multi-page (page 1): tribunal=TJSP + tamanho_pagina=10 (no filters).
    #    Pulls the 10 documents with the smallest id.keyword in the TJSP
    #    index — deterministic by sort order. ``tamanho_pagina=10`` e o
    #    minimo permitido pelo schema (``Field(ge=10)``), alinhado com a
    #    doc oficial da API publica do CNJ.
    payload_p1 = build_payload(tamanho_pagina=10)
    body_p1 = _capture(session, payload_p1, dest, "results_normal_page_01.json")

    hits_p1 = body_p1.get("hits", {}).get("hits") or []
    if len(hits_p1) < 10:
        raise SystemExit(
            f"[datajud] page 1 returned {len(hits_p1)} hits, expected 10. "
            "Cannot capture page 2 deterministically."
        )

    # 2) Multi-page (page 2): same query + search_after = sort of last hit.
    last_sort = hits_p1[-1].get("sort")
    if last_sort is None:
        raise SystemExit("[datajud] last hit on page 1 missing 'sort' field.")
    payload_p2 = build_payload(tamanho_pagina=10, search_after=last_sort)
    _capture(session, payload_p2, dest, "results_normal_page_02.json")
    # Note: the capture deliberately does NOT trim page 2 — the contract
    # only requires ``len(hits) < tamanho_pagina (10)`` para encerrar a
    # paginacao. Even if page 2 fills with 10 hits, the early break is
    # also covered by ``test_single_page`` and ``test_no_results``.

    # 3) Single-page: filter by a specific CNJ from page 1 + tamanho_pagina=1000.
    cnj_p1 = (hits_p1[0].get("_source") or {}).get("numeroProcesso")
    if not cnj_p1:
        raise SystemExit(
            "[datajud] page 1 hit 0 missing _source.numeroProcesso; "
            "cannot build single_page query."
        )
    logger.info("[datajud] single_page CNJ: %s", cnj_p1)
    payload_sp = build_payload(numero_processo=cnj_p1, tamanho_pagina=1000)
    _capture(session, payload_sp, dest, "single_page.json")

    # 4) No-results: filter by a 20-digit CNJ that does not exist in the TJSP
    #    index. We hit api_publica_tjsp directly (rather than letting the
    #    client infer the alias from the CNJ digits) to guarantee the API is
    #    actually called — passing only the bogus CNJ would short-circuit
    #    inside the client when its (id_justica, id_tribunal) are unmapped.
    payload_nr = build_payload(
        numero_processo="00000000000000000000",
        tamanho_pagina=1000,
    )
    # We bypass the client and target api_publica_tjsp directly: the
    # numeroProcesso filter alone returns zero hits regardless of which
    # tribunal index we hit.
    _capture(session, payload_nr, dest, "no_results.json")

    # 5) Single-page com movimentações: o mesmo CNJ com ``mostrar_movs=True``.
    #    Fica por último porque recusa processo sem movimentos sem derrubar
    #    os samples acima.
    _capture_com_movs(session, dest, cnj_p1)

    logger.info("[datajud] all samples written to %s", dest)


if __name__ == "__main__":
    main()
