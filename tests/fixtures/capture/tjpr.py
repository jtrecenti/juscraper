"""Capture cjsg samples for TJPR.

Run from repo root::

    python -m tests.fixtures.capture.tjpr

Saves raw HTML responses under ``tests/tjpr/samples/cjsg/``. TJPR's flow
involves a GET home (lands ``JSESSIONID`` in the session cookie jar),
POST per page, and an extra GET per row that contains "Leia mais..."
(``visualizarDecisao.do?actionType=exibirTextoCompleto``).

The capture installs a response hook on the scraper's ``Session`` that
classifies each response by URL/scenario. Files produced:

- ``home.html`` — landing page (the scraper hits it once per ``cjsg``
  call, in ``cjsg_download``).
- ``results_normal_page_NN.html`` — one per POST in the ``typical``
  scenario (multi-page pagination).
- ``single_page.html`` — single POST for a search whose results fit on
  one page ("quilombola", 6 hits as of 2026-09): both paginators render
  "Última Página" disabled (``a.arrowLastOff``, no href).
- ``no_results.html`` — single POST with zero hits.
- ``results_sem_termo.html`` — single POST for an empty search
  (``pesquisa=""``), whose truncated rows are completed too.
- ``ementa_completa.html`` — the first GET extra of the ``typical``
  scenario (plain text, with the search term highlighted in
  ``<span class='high'>``). The contract tests reuse it for all
  "Leia mais..." calls.
- ``inteiro_teor_completo.html`` — the POST that ``cjsg`` sends with
  ``incluir_inteiro_teor=True``, for the four decisions of
  ``DECISOES_DO_INTEIRO_TEOR``, without any cut in the texts.
- ``decisao_com_arquivo.html`` and ``decisao_em_segredo.html`` — the decision
  page that ``baixar_acordao`` opens to find the link of the file.

``python -m tests.fixtures.capture.tjpr inteiro_teor`` captures only the last
three (3 requests).

Not captured here: ``ementa_completa_cidh.html`` (Corte IDH case 120,
``actionType=exibirTextoCompletoCidh``), ``parser_edge_cases.html``
(hand-written) and ``pagina_intranet.html``, the portal page that
``pesquisa.do?actionType=exibirTextoCompleto`` returned instead of the
ementa until 2026-11.
"""
from __future__ import annotations

import logging
import sys
import time
from urllib.parse import parse_qs, urlparse

import juscraper as jus
from juscraper.courts.tjpr.inteiro_teor import buscar_textos, conferir_bloqueio, url_da_decisao

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

# As mais curtas entre as vistas em 24/12/2026, uma de cada caso.
DECISOES_DO_INTEIRO_TEOR = {
    "acordao": "2100000037895711",
    "monocratica": "4100000004794252",
    "em_segredo": "4100000006705582",
    "texto_vazio": "173958",  # de 1998: o portal publica sem o texto; a ementa não cita as partes
}


def capturar_inteiro_teor() -> None:
    """Capture o texto das decisões de ``DECISOES_DO_INTEIRO_TEOR`` e a página de duas delas."""
    dest = samples_dir_for("tjpr", "cjsg")
    session = jus.scraper("tjpr").session

    def pedir(nome: str, method: str, url: str, **kwargs):
        kwargs = {chave: valor for chave, valor in kwargs.items() if chave not in {"perfil", "on_response"}}
        resp = session.request(method, url, timeout=60, **kwargs)
        conferir_bloqueio(resp)
        resp.raise_for_status()
        dump(dest / nome, resp.content)
        logger.info("[tjpr/inteiro_teor] -> %s", nome)
        return resp

    # O mesmo pedido do raspador, que confere se vieram as decisões pedidas.
    buscar_textos(
        lambda method, url, **kwargs: pedir("inteiro_teor_completo.html", method, url, **kwargs),
        list(DECISOES_DO_INTEIRO_TEOR.values()),
    )
    for nome, caso in (("decisao_com_arquivo.html", "monocratica"), ("decisao_em_segredo.html", "em_segredo")):
        time.sleep(3)  # o CloudFront do portal limita os pedidos por IP
        pedir(nome, "GET", url_da_decisao(DECISOES_DO_INTEIRO_TEOR[caso]))


def _classify(url: str, kind: str, scenario: str, page_counter: dict[str, int]) -> str | None:
    """Pick the filename to use for the given response, or ``None`` to skip."""
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    action = (params.get("actionType") or [""])[0]

    if kind == "GET" and not action:
        return "home.html"

    if kind == "GET" and action == "exibirTextoCompleto":
        return "ementa_completa.html" if scenario == "typical" else None

    if kind == "POST":
        if scenario == "typical":
            page_counter[scenario] = page_counter.get(scenario, 0) + 1
            return f"results_normal_page_{page_counter[scenario]:02d}.html"
        return f"{scenario}.html"

    return None


def main() -> None:
    """Capture cjsg HTML samples for TJPR."""
    dest = samples_dir_for("tjpr", "cjsg")
    scraper = jus.scraper("tjpr")

    state: dict = {"scenario": None}
    page_counter: dict[str, int] = {}
    seen_files: set[str] = set()

    def hook(resp, *_args, **_kwargs):
        scenario = state.get("scenario")
        if scenario is None:
            return resp
        kind = resp.request.method or "GET"
        filename = _classify(resp.url, kind, scenario, page_counter)
        if filename and filename not in seen_files:
            dump(dest / filename, resp.content)
            logger.info("[tjpr/%s] -> %s", scenario, filename)
            seen_files.add(filename)
        return resp

    scraper.session.hooks["response"].append(hook)

    # Typical: 2-page pagination + N "Leia mais..." GETs (we keep one).
    state["scenario"] = "typical"
    seen_files.clear()
    df = scraper.cjsg("dano moral", paginas=range(1, 3))
    logger.info("[tjpr/typical] DataFrame columns: %s", list(df.columns))
    logger.info("[tjpr/typical] rows: %s", len(df))

    # Single page: a query whose hits fit on one page, so the paginator
    # renders "Última Página" disabled.
    state["scenario"] = "single_page"
    seen_files.clear()
    df = scraper.cjsg("quilombola", paginas=1)
    logger.info("[tjpr/single_page] rows: %s", len(df))

    # Empty search: no term, every row's ementa without highlight.
    state["scenario"] = "results_sem_termo"
    seen_files.clear()
    df = scraper.cjsg("", paginas=1)
    logger.info("[tjpr/results_sem_termo] rows: %s", len(df))

    # Zero hits.
    state["scenario"] = "no_results"
    seen_files.clear()
    df = scraper.cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=1)
    logger.info("[tjpr/no_results] rows: %s (expected 0)", len(df))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] == ["inteiro_teor"]:
        capturar_inteiro_teor()
    else:
        main()
        capturar_inteiro_teor()
