"""Capture cjsg samples for TJAP.

Run from repo root::

    python -m tests.fixtures.capture.tjap
    python -m tests.fixtures.capture.tjap insuficientes  # só a recusa da busca sem critério
"""
import json
import logging
import sys

import requests

import juscraper as jus
from juscraper.courts.tjap.download import BASE_URL, FRONT_URL, RESULTS_PER_PAGE, _build_payload

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)


def _capture(session: requests.Session, dest, pesquisa: str, pagina: int, filename: str) -> None:
    offset = (pagina - 1) * RESULTS_PER_PAGE
    payload = _build_payload(pesquisa, offset=offset)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    response = session.post(
        BASE_URL,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": FRONT_URL,
            "tucujuris-front-url": FRONT_URL,
        },
        timeout=30,
    )
    response.raise_for_status()
    dump(dest / filename, response.content)
    logger.info("[tjap] wrote %s", filename)


def main() -> None:
    """Capture cjsg JSON samples for TJAP."""
    dest = samples_dir_for("tjap", "cjsg")
    session = requests.Session()
    session.headers.update({"User-Agent": "juscraper/0.1 (https://github.com/jtrecenti/juscraper)"})

    _capture(session, dest, "dano moral", 1, "results_normal_page_01.json")
    _capture(session, dest, "dano moral", 2, "results_normal_page_02.json")
    _capture(session, dest, "mandado de seguranca", 1, "single_page.json")
    _capture(session, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json")


def capture_parametros_insuficientes() -> None:
    """Grava ``parametros_insuficientes.json``: a recusa do Tucujuris à busca sem critério.

    O envelope vem com ``status`` ``ERRO``, a mensagem "Parametros
    insuficientes para a consulta." e, em ``detalhe``, a pilha de chamadas do
    servidor (30/11/2026). Usa a sessão do raspador; é conferido antes de ser
    gravado.

    Raises:
        RuntimeError: A resposta não é essa recusa; nada é gravado.
    """
    resposta = jus.scraper("tjap").session.post(
        BASE_URL,
        json=_build_payload(""),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": FRONT_URL,
            "tucujuris-front-url": FRONT_URL,
        },
        timeout=30,
    )
    dados = resposta.json() if "json" in resposta.headers.get("Content-Type", "") else None
    if not isinstance(dados, dict) or dados.get("mensagem") != "Parametros insuficientes para a consulta.":
        raise RuntimeError(
            f"[tjap] esperava a recusa 'Parametros insuficientes', veio HTTP {resposta.status_code}: "
            f"{resposta.text[:200]!r}; nada foi gravado"
        )
    dump(samples_dir_for("tjap", "cjsg") / "parametros_insuficientes.json", resposta.content)
    logger.info("[tjap] wrote parametros_insuficientes.json")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] == ["insuficientes"]:
        capture_parametros_insuficientes()
    else:
        main()
        capture_parametros_insuficientes()
