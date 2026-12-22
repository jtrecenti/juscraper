"""Capture cjsg samples for TJPB.

Run from repo root::

    python -m tests.fixtures.capture.tjpb

Saves raw JSON responses (Laravel + Elasticsearch) under
``tests/tjpb/samples/cjsg/``. Heavy ``inteiro_teor`` blobs on each hit are
truncated — the parser only needs ementa/numero_processo/dt_ementa.
"""
import json
import logging

import requests

from juscraper.courts.tjpb.download import SEARCH_URL, build_cjsg_payload, fetch_csrf_token
from juscraper.courts.tjpb.schemas import InputCJSGTJPB

from ._util import dump, request_fn_da_sessao, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

_HIT_TRUNCATE = {"inteiro_teor": 500, "ementa": 1500}


def _minify(raw: bytes) -> bytes:
    data = json.loads(raw)
    for hit in data.get("hits", []) or []:
        truncar_campos(hit, _HIT_TRUNCATE)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _capture(session: requests.Session, dest, xsrf_token: str, pesquisa: str,  # noqa: PLR0913 - um campo por pedido da captura
             page: int, filename: str, *, dt_inicio: str = "", dt_fim: str = "") -> None:
    inp = InputCJSGTJPB(pesquisa=pesquisa, data_julgamento_inicio=dt_inicio, data_julgamento_fim=dt_fim)
    payload = build_cjsg_payload(inp, page=page)
    response = session.post(
        SEARCH_URL,
        json=payload,
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "X-XSRF-TOKEN": xsrf_token,
        },
        timeout=60,
    )
    response.raise_for_status()
    dump(dest / filename, _minify(response.content))
    logger.info("[tjpb] wrote %s (page=%s, bytes=%s)", filename, page, len(response.content))


def main() -> None:
    """Capture cjsg JSON samples for TJPB."""
    dest = samples_dir_for("tjpb", "cjsg")
    session = sessao_de_captura()

    xsrf_token = fetch_csrf_token(request_fn_da_sessao(session))

    _capture(session, dest, xsrf_token, "dano moral", 1, "results_normal_page_01.json")
    _capture(session, dest, xsrf_token, "dano moral", 2, "results_normal_page_02.json")
    _capture(session, dest, xsrf_token, "usucapiao extraordinario imovel rural",
             1, "single_page.json")
    # Filtro de data: a API só o aceita em DD/MM/AAAA (build_cjsg_payload converte).
    _capture(session, dest, xsrf_token, "dano moral", 1, "filtro_data.json",
             dt_inicio="2024-01-01", dt_fim="2024-12-31")
    _capture(session, dest, xsrf_token, "juscraper_probe_zero_hits_xyzqwe",
             1, "no_results.json")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
