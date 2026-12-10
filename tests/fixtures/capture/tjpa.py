"""Capture cjsg samples for TJPA.

Run from repo root::

    python -m tests.fixtures.capture.tjpa

Saves raw JSON responses (BFF) under ``tests/tjpa/samples/cjsg/``.
The BFF paginates 0-based server-side — passing user-facing page 1
means we send ``page=0`` in the body. Post-processes each response
to drop ``facets``/``highlighting``/``consultaUtilizada`` at the top
level and the heavy ``textooriginal``/``textopuro``/``*Highlight``
fields per hit (parser only reads ``ementatextopuro``). Keeps samples
under ~200 KB.
"""
import json
import logging
from typing import Any

from juscraper.courts.tjpa.client import TJPAScraper
from juscraper.courts.tjpa.download import build_cjsg_payload, post_cjsg
from juscraper.courts.tjpa.schemas import InputCJSGTJPA

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

# Top-level keys the parser ignores under ``data``; drop from samples.
# ``highlighting`` is a defensive entry — not present in current captures,
# but the Elasticsearch BFF may include it if highlight config changes.
_DATA_DROP = {"facets", "highlighting", "consultaUtilizada"}

# Per-hit heavy fields: drop entirely (parser reads only ``ementatextopuro``
# and a handful of metadata fields documented in ``tjpa/parse.py``).
_HIT_DROP = {
    "textooriginal",
    "textopuro",
    "textoementa",
    "textopuroHighlight",
    "ementatextopuroHighlight",
    "binario",
}


def _minify(raw: bytes) -> bytes:
    data = json.loads(raw)
    payload = data.get("data")
    if isinstance(payload, dict):
        for key in _DATA_DROP:
            payload.pop(key, None)
        for hit in payload.get("content", []) or []:
            for field in _HIT_DROP:
                hit.pop(field, None)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _capture(scraper: TJPAScraper, dest, pesquisa: str, pagina_1based: int, filename: str, **filtros: Any) -> None:
    payload = build_cjsg_payload(InputCJSGTJPA(pesquisa=pesquisa, **filtros), pagina_0based=pagina_1based - 1)
    response = post_cjsg(scraper._request_with_retry, payload)
    response.encoding = "utf-8"
    dump(dest / filename, _minify(response.content))
    logger.info("[tjpa] wrote %s", filename)


def main() -> None:
    """Capture cjsg JSON samples for TJPA."""
    dest = samples_dir_for("tjpa", "cjsg")
    scraper = TJPAScraper()

    _capture(scraper, dest, "dano moral", 1, "results_normal_page_01.json")
    _capture(scraper, dest, "dano moral", 2, "results_normal_page_02.json")
    _capture(scraper, dest, "mandado de seguranca", 1, "single_page.json")
    _capture(scraper, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json")
    capturar_divisao(scraper, dest)


def capturar_divisao(scraper: TJPAScraper, dest) -> None:
    """Samples da divisão por data: a resposta no teto, a janela abaixo dele e decisões de datas variadas.

    ``teto_sem_termo.json`` é a busca sem termo, que passa do teto e traz
    ``excedeuLimiteTecnico``/``limiteMaximo``; ``janela_abaixo_do_teto.json``,
    um dia só, sem esses sinais. As duas páginas de 2024 por relevância
    espalham as datas de julgamento pelo ano, para o portal de mentira de
    ``tests/tjpa/test_cjsg_auto_chunk_contract.py`` filtrar por data.
    """
    _capture(scraper, dest, "", 1, "teto_sem_termo.json")
    um_dia = {"data_julgamento_inicio": "2024-03-05", "data_julgamento_fim": "2024-03-05"}
    _capture(scraper, dest, "", 1, "janela_abaixo_do_teto.json", **um_dia)
    ano = {"data_julgamento_inicio": "2024-01-01", "data_julgamento_fim": "2024-12-31", "sort_by": "relevancia"}
    for pagina in (1, 2):
        _capture(scraper, dest, "dano moral", pagina, f"datas_variadas_page_{pagina:02d}.json", **ano)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
