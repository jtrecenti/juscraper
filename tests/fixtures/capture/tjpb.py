"""Capture cjsg samples for TJPB.

Run from repo root::

    python -m tests.fixtures.capture.tjpb

Saves raw JSON responses (Laravel + Elasticsearch) under
``tests/tjpb/samples/cjsg/``, uncut. Each search hit carries only ``ementa``
(which the server itself cuts at 500 characters, plus ``...``),
``numero_processo``, ``dt_ementa``, ``_id`` and ``_score``. The full text is not
in the search: it comes from ``/api/jurisprudencia/view/<_id>``, one request per
decision, and goes to ``documento_*.json``::

    python -m tests.fixtures.capture.tjpb --documentos
"""
import json
import logging
import re
import sys
import time

import requests

from juscraper.courts.tjpb.acordao import url_do_documento
from juscraper.courts.tjpb.download import SEARCH_URL, build_cjsg_payload, fetch_csrf_token
from juscraper.courts.tjpb.schemas import InputCJSGTJPB

from ._pseudonimizar import hash_do_nome, lote_pseudonimizado
from ._util import dump, request_fn_da_sessao, samples_dir_for, sessao_de_captura

logger = logging.getLogger(__name__)

#: Os inteiros teores gravados: arquivo -> ``_id`` (24/12/2026).
DOCUMENTOS = {
    # A primeira decisão de ``results_normal_page_01.json``.
    "documento_acordao.json": "AZGBeMGTVRNZWoBh1-rr",
    # Uma monocrática do mesmo processo: o registro repete a ementa e a data do acórdão.
    "documento_monocratica.json": "AZGBeMCJVRNZWoBh1-rd",
    # A resposta ao id que o portal não conhece.
    "documento_inexistente.json": "AZYsPDrYEuDQsCBjfIGx",
}

_PRENOME = re.compile(r"RECORRENTE:(?:&nbsp;|\s)*([A-ZÀ-Ý]{3,})")


def _minify(raw: bytes) -> bytes:
    return json.dumps(json.loads(raw), ensure_ascii=False, separators=(",", ":")).encode("utf-8")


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


def capturar_documentos(session: requests.Session, dest) -> None:
    """Grava os inteiros teores de :data:`DOCUMENTOS`, sem corte, num lote só: são do mesmo processo."""
    respostas = {}
    for filename, id_documento in DOCUMENTOS.items():
        time.sleep(1)
        response = session.get(url_do_documento(id_documento), timeout=60)
        response.raise_for_status()
        respostas[filename] = _minify(response.content)
    # O voto cita a parte também só pelo prenome, que o extrator não acha. Sai da resposta, porque o hash
    # de uma palavra só, escrito aqui, deixaria descobrir o nome.
    prenomes = {hash_do_nome(nome) for corpo in respostas.values() for nome in _PRENOME.findall(corpo.decode())}
    with lote_pseudonimizado(partes_hash=sorted(prenomes)):
        for filename, corpo in respostas.items():
            dump(dest / filename, corpo)
            logger.info("[tjpb] wrote %s (bytes=%s)", filename, len(corpo))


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
    capturar_documentos(session, dest)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if "--documentos" in sys.argv[1:]:
        capturar_documentos(sessao_de_captura(), samples_dir_for("tjpb", "cjsg"))
    else:
        main()
