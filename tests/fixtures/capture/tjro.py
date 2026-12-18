"""Capture cjsg samples for TJRO.

Run from repo root::

    python -m tests.fixtures.capture.tjro

Saves raw JSON responses (Elasticsearch) under
``tests/tjro/samples/cjsg/``. Paginates via ``from`` offset — each
user-facing page is ``(p-1)*RESULTS_PER_PAGE``.

``python -m tests.fixtures.capture.tjro bloqueio`` grava só
``bloqueio_robotizacao.html``, a página do WAF que o portal serve com HTTP 200
ao pedido sem os cabeçalhos do ``cjsg`` (``CJSG_HEADERS``).

``python -m tests.fixtures.capture.tjro desafio`` grava só ``desafio_f5.html``,
o desafio em JavaScript do F5 (TSPD), que o portal serviu com HTTP 200 ao
pedido só com User-Agent de navegador em 16/12/2026. O sample atual são os
3.000 primeiros caracteres desse desafio, como a sessão do #1125 os
registrou: em 18/12/2026, o mesmo pedido (e as variações sem ``Referer``)
recebeu o JSON, e o modo ``desafio`` não teve o que gravar. Rodar de novo
quando o portal voltar a desafiar grava a página inteira.
"""
import json
import logging
import sys

import requests

import juscraper as jus
from juscraper.core.anti_bot import BROWSER_HEADERS
from juscraper.core.exceptions import BotChallengeBlockedError, DesafioF5Error
from juscraper.core.parse_utils import corpo_json
from juscraper.courts.tjro.download import BASE_URL, RESULTS_PER_PAGE, build_cjsg_payload, conferir_bloqueio
from juscraper.courts.tjro.schemas import InputCJSGTJRO

from ._util import dump, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

# Heavy field on each hit: truncate HTML blob to keep samples small.
_HIT_TRUNCATE = {"ds_modelo_documento": 500}


def _minify(raw: bytes) -> bytes:
    data = json.loads(raw)
    for hit in data.get("hits", {}).get("hits", []) or []:
        src = hit.get("_source", {}) or {}
        truncar_campos(src, _HIT_TRUNCATE)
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
    session = jus.scraper("tjro").session  # com os cabeçalhos do ``cjsg``

    _capture(session, dest, "dano moral", 1, "results_normal_page_01.json")
    _capture(session, dest, "dano moral", 2, "results_normal_page_02.json")
    _capture(session, dest, "mandado de seguranca", 1, "single_page.json")
    _capture(session, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json")
    # Página 501 de uma busca com 72 páginas: além do total, dentro do teto de 10.000.
    _capture(session, dest, "usucapião tabular", 501, "alem_do_total.json")


def capture_bloqueio() -> None:
    """Grava ``bloqueio_robotizacao.html``, a página "STIC - Página Bloqueada" do WAF do TJRO.

    Usa a sessão de captura, sem os cabeçalhos do ``cjsg`` (``CJSG_HEADERS``) e
    só com o User-Agent ``juscraper/...``: de 30/11 a 16/12/2026, o portal
    serviu esta página com HTTP 200 a todo pedido com esse UA. A
    página é conferida como no raspador (``conferir_bloqueio``) antes de ser
    gravada. Se vier o JSON da busca, o bloqueio acabou: avisa e o sample
    gravado fica como está.

    Raises:
        RuntimeError: A resposta não é a página de bloqueio nem JSON; nada é
            gravado.
    """
    payload = build_cjsg_payload(InputCJSGTJRO(pesquisa="dano moral"))
    resposta = sessao_de_captura().post(BASE_URL, json=payload, timeout=30)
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


def capture_desafio() -> None:
    """Grava ``desafio_f5.html``, o desafio em JavaScript do F5 (TSPD) no lugar do JSON.

    Faz o pedido que recebeu o desafio em 16/12/2026: só com o User-Agent de
    navegador, sem ``Accept``, ``Origin`` nem ``Referer``. O desafio não
    depende só dos cabeçalhos: em 18/12/2026, este pedido recebeu o JSON. A
    página é conferida como no raspador (``conferir_bloqueio``, que levanta
    :class:`DesafioF5Error`) antes de ser gravada; o desafio não traz dado
    pessoal.

    Raises:
        RuntimeError: A resposta não é o desafio (JSON, ou a "Página
            Bloqueada" do IP que passou do volume); nada é gravado.
    """
    payload = build_cjsg_payload(InputCJSGTJRO(pesquisa="dano moral"))
    cabecalhos = {"User-Agent": BROWSER_HEADERS["User-Agent"]}
    resposta = requests.post(BASE_URL, json=payload, headers=cabecalhos, timeout=30)
    try:
        conferir_bloqueio(resposta)
    except DesafioF5Error:
        dump(samples_dir_for("tjro", "cjsg") / "desafio_f5.html", resposta.content)
        logger.info("[tjro] wrote desafio_f5.html (bytes=%s)", len(resposta.content))
        return
    except BotChallengeBlockedError as erro:
        raise RuntimeError(f"[tjro] veio a página de bloqueio, não o desafio; nada foi gravado: {erro}") from erro
    raise RuntimeError(
        f"[tjro] esperava o desafio do F5, veio HTTP {resposta.status_code} "
        f"({resposta.headers.get('Content-Type')!r}); nada foi gravado"
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] == ["bloqueio"]:
        capture_bloqueio()
    elif sys.argv[1:] == ["desafio"]:
        capture_desafio()
    else:
        main()
