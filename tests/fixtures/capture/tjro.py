"""Capture cjsg samples for TJRO.

Run from repo root::

    python -m tests.fixtures.capture.tjro

Saves raw JSON responses (Elasticsearch) under
``tests/tjro/samples/cjsg/``. Paginates via ``from`` offset — each
user-facing page is ``(p-1)*RESULTS_PER_PAGE``.

``python -m tests.fixtures.capture.tjro bloqueio`` grava só
``bloqueio_robotizacao.html``, a página do WAF que o portal serve com HTTP 200
ao User-Agent do raspador.
"""
import json
import logging
import sys

import requests

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.parse_utils import corpo_json
from juscraper.courts.tjro.download import BASE_URL, RESULTS_PER_PAGE, build_cjsg_payload, conferir_bloqueio
from juscraper.courts.tjro.schemas import InputCJSGTJRO

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

# Heavy field on each hit: truncate HTML blob to keep samples small.
_HIT_TRUNCATE = {"ds_modelo_documento": 500}


def _truncate(val, max_len: int):
    if isinstance(val, str) and len(val) > max_len:
        return val[:max_len] + "..."
    return val


def _minify(raw: bytes) -> bytes:
    data = json.loads(raw)
    for hit in data.get("hits", {}).get("hits", []) or []:
        src = hit.get("_source", {}) or {}
        for field, max_len in _HIT_TRUNCATE.items():
            if field in src:
                src[field] = _truncate(src[field], max_len)
        # Drop highlight duplicates: parser doesn't read them.
        hit.pop("highlight", None)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _capture(session: requests.Session, dest, pesquisa: str, pagina_1based: int, filename: str) -> None:
    offset = (pagina_1based - 1) * RESULTS_PER_PAGE
    payload = build_cjsg_payload(InputCJSGTJRO(pesquisa=pesquisa), offset=offset)
    response = session.post(BASE_URL, json=payload, timeout=30)
    response.raise_for_status()
    dump(dest / filename, _minify(response.content))
    logger.info("[tjro] wrote %s", filename)


def main() -> None:
    """Capture cjsg JSON samples for TJRO."""
    dest = samples_dir_for("tjro", "cjsg")
    session = requests.Session()
    session.headers.update({
        "User-Agent": "juscraper/0.1 (https://github.com/jtrecenti/juscraper)",
    })

    _capture(session, dest, "dano moral", 1, "results_normal_page_01.json")
    _capture(session, dest, "dano moral", 2, "results_normal_page_02.json")
    _capture(session, dest, "mandado de seguranca", 1, "single_page.json")
    _capture(session, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json")
    # Página 501 de uma busca com 72 páginas: além do total, dentro do teto de 10.000.
    _capture(session, dest, "usucapião tabular", 501, "alem_do_total.json")


def capture_bloqueio() -> None:
    """Grava ``bloqueio_robotizacao.html``, a página "STIC - Página Bloqueada" do WAF do TJRO.

    Usa a sessão do raspador, com o User-Agent dele: de 30/11 a 01/12/2026, o
    portal serviu esta página com HTTP 200 a todo pedido com esse UA. A
    página é conferida como no raspador (``conferir_bloqueio``) antes de ser
    gravada. Se vier o JSON da busca, o bloqueio acabou: avisa e o sample
    gravado fica como está.

    Raises:
        RuntimeError: A resposta não é a página de bloqueio nem JSON; nada é
            gravado.
    """
    payload = build_cjsg_payload(InputCJSGTJRO(pesquisa="dano moral"))
    resposta = jus.scraper("tjro").session.post(BASE_URL, json=payload, timeout=30)
    try:
        conferir_bloqueio(resposta)
    except BotChallengeBlockedError:
        dump(samples_dir_for("tjro", "cjsg") / "bloqueio_robotizacao.html", resposta.content)
        logger.info("[tjro] wrote bloqueio_robotizacao.html (bytes=%s)", len(resposta.content))
        return
    if corpo_json(resposta) is not None:
        logger.warning(
            "[tjro] o portal respondeu a busca com JSON, sem bloqueio; bloqueio_robotizacao.html fica como está"
        )
        return
    raise RuntimeError(
        f"[tjro] esperava a página de bloqueio ou JSON, veio HTTP {resposta.status_code} "
        f"({resposta.headers.get('Content-Type')!r}); nada foi gravado"
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] == ["bloqueio"]:
        capture_bloqueio()
    else:
        main()
