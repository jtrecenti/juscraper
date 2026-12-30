"""Capture cjsg samples for TJPR.

Run from repo root::

    python -m tests.fixtures.capture.tjpr

Saves raw HTML responses under ``tests/tjpr/samples/cjsg/``. TJPR's flow
involves a GET home (lands ``JSESSIONID`` in the session cookie jar) and,
per page, a POST for the search and another for the ementas of the rows that
contain "Leia mais..." (``visualizarDecisao.do?actionType=visualizar``).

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
- ``ementa_completa.html`` — the ementa of the first "Leia mais..." row of
  the ``typical`` scenario, from the GET that ``cjsg`` only uses as a fallback
  (plain text, with the search term highlighted in ``<span class='high'>``).
- ``ementas_das_selecionadas.html`` — the POST that brings the complete
  ementas of the "Leia mais..." rows of ``single_page.html``, without the text
  of the decisions, which that test does not read and which names the parties.
- ``inteiro_teor_completo.html`` — the POST that ``cjsg`` sends with
  ``incluir_inteiro_teor=True``, for the four decisions of
  ``DECISOES_DO_INTEIRO_TEOR``, without any cut in the texts.
- ``busca_no_inteiro_teor.html`` and ``selecionadas_do_inteiro_teor.html`` — the
  search with ``buscar_em="inteiro_teor"`` ("quilombola", decided in the first
  half of 2025) and the POST that completes its rows. One of them is a
  monocratic decision without ementa, in whose place the list shows the
  beginning of the text.
- ``extinto_tribunal_de_alcada.html`` — a search in 2003, with rows whose court
  body is marked "(extinto TA)".
- ``decisao_com_arquivo.html`` and ``decisao_em_segredo.html`` — the decision
  page that ``baixar_acordaos`` opens to find the link of the file.

``python -m tests.fixtures.capture.tjpr inteiro_teor`` captures only
``inteiro_teor_completo.html`` and the two ``decisao_*.html`` (3 requests),
``... tjpr ementas`` only ``ementas_das_selecionadas.html`` (1 request, for the
rows of the saved ``single_page.html``), ``... tjpr busca_no_inteiro_teor``
only the two of that search (3 requests), and ``... tjpr extinto_ta`` only
``extinto_tribunal_de_alcada.html`` (3 requests).

``... tjpr numero`` captures only ``numero_do_processo.html`` and
``numero_sem_decisao.html`` (4 requests), the searches by case number: one with
a ruling, and one of the court's new system, with none. Both bring a ruling of
the Corte IDH, as every search does.

Not captured here: ``ementa_completa_cidh.html`` (Corte IDH case 120,
``actionType=exibirTextoCompletoCidh``), ``parser_edge_cases.html``
(hand-written) and ``pagina_intranet.html``, the portal page that
``pesquisa.do?actionType=exibirTextoCompleto`` returned instead of the
ementa until 2026-11.
"""
from __future__ import annotations

import logging
import re
import sys
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import juscraper as jus
from juscraper.core.http import requisitar_pelo_raspador
from juscraper.courts.tjpr.download import get_ementa_completa
from juscraper.courts.tjpr.inteiro_teor import (
    conferir_bloqueio,
    pedir_selecionadas,
    url_da_decisao,
)
from juscraper.courts.tjpr.parse import ementas_cortadas

from ._util import dump, respostas_da_sessao, samples_dir_for

logger = logging.getLogger(__name__)

# As mais curtas entre as vistas em 24/12/2026, uma de cada caso.
DECISOES_DO_INTEIRO_TEOR = {
    "acordao": "2100000037895711",
    "monocratica": "4100000004794252",
    "em_segredo": "4100000006705582",
    "texto_vazio": "173958",  # de 1998: o portal publica sem o texto; a ementa não cita as partes
}

#: Busca pequena que traz acórdãos e uma monocrática sem ementa (5 decisões em 26/12/2026; na ementa, nenhuma).
BUSCA_NO_INTEIRO_TEOR: dict[str, Any] = {
    "pesquisa": "quilombola",
    "buscar_em": "inteiro_teor",
    "data_julgamento_inicio": "01/01/2025",
    "data_julgamento_fim": "30/06/2025",
}


#: Busca pequena com acórdãos do Tribunal de Justiça e do Tribunal de Alçada, extinto (26/12/2026).
BUSCA_DO_EXTINTO_TA: dict[str, Any] = {
    "pesquisa": "usufruto",
    "data_julgamento_inicio": "01/03/2003",
    "data_julgamento_fim": "30/04/2003",
}


def capturar_inteiro_teor() -> None:
    """Capture o texto das decisões de ``DECISOES_DO_INTEIRO_TEOR`` e a página de duas delas."""
    dest = samples_dir_for("tjpr", "cjsg")
    pedir_pelo_raspador = requisitar_pelo_raspador(jus.scraper("tjpr"))

    def pedir(nome: str, method: str, url: str, **kwargs):
        resp = pedir_pelo_raspador(method, url, **kwargs)
        dump(dest / nome, resp.content)
        logger.info("[tjpr/inteiro_teor] -> %s", nome)
        return resp

    # O mesmo pedido do raspador, que confere se vieram as decisões pedidas.
    ids = list(DECISOES_DO_INTEIRO_TEOR.values())
    pedir_selecionadas(
        lambda method, url, **kwargs: pedir("inteiro_teor_completo.html", method, url, **kwargs),
        ids,
        exigir_todas=True,
    )
    for nome, caso in (("decisao_com_arquivo.html", "monocratica"), ("decisao_em_segredo.html", "em_segredo")):
        time.sleep(3)  # o CloudFront do portal limita os pedidos por IP
        url = url_da_decisao(DECISOES_DO_INTEIRO_TEOR[caso])
        pedir(nome, "GET", url, perfil="inteiro_teor", on_response=conferir_bloqueio)


def capturar_ementas() -> None:
    """Capture as ementas completas das linhas cortadas do ``single_page.html`` gravado."""
    dest = samples_dir_for("tjpr", "cjsg")
    cortadas = ementas_cortadas((dest / "single_page.html").read_text(encoding="utf-8"), incluir_corte_idh=False)
    html = pedir_selecionadas(
        requisitar_pelo_raspador(jus.scraper("tjpr")),
        [cortada.id_registro for cortada in cortadas],
        exigir_todas=True,
    )
    sem_o_texto = re.sub(r'(<div id="texto\d+">).*?(</div>\s*</td>)', r"\1\2", html, flags=re.DOTALL)
    dump(dest / "ementas_das_selecionadas.html", sem_o_texto.encode())
    logger.info("[tjpr/ementas] -> ementas_das_selecionadas.html")


def capturar_busca_no_inteiro_teor() -> None:
    """Capture a busca de ``BUSCA_NO_INTEIRO_TEOR`` e a página que completa as linhas dela."""
    dest = samples_dir_for("tjpr", "cjsg")
    scraper = jus.scraper("tjpr", sleep_time=3)
    with respostas_da_sessao(scraper.session) as respostas:
        scraper.cjsg(paginas=1, **BUSCA_NO_INTEIRO_TEOR)
    _home, busca, selecionadas = respostas
    dump(dest / "busca_no_inteiro_teor.html", busca.content)
    dump(dest / "selecionadas_do_inteiro_teor.html", selecionadas.content)


def capturar_extinto_ta() -> None:
    """Capture a lista de ``BUSCA_DO_EXTINTO_TA``; a resposta que completa as ementas não é gravada."""
    scraper = jus.scraper("tjpr", sleep_time=3)
    with respostas_da_sessao(scraper.session) as respostas:
        scraper.cjsg(paginas=1, **BUSCA_DO_EXTINTO_TA)
    dump(samples_dir_for("tjpr", "cjsg") / "extinto_tribunal_de_alcada.html", respostas[1].content)


#: Um processo com decisão na busca e um do sistema novo, que não está nela (29/12/2026).
NUMEROS = {"do_processo": "0002216-78.2021.8.16.0000", "sem_decisao": "6000075-74.2026.8.16.0075"}


def capturar_numero() -> None:
    """Capture as buscas pelos números de ``NUMEROS``; a resposta que completa as ementas não é gravada."""
    scraper = jus.scraper("tjpr", sleep_time=3)
    for nome, numero in NUMEROS.items():
        with respostas_da_sessao(scraper.session) as respostas:
            scraper.cjsg_download("", paginas=1, numero_processo=numero)
        dump(samples_dir_for("tjpr", "cjsg") / f"numero_{nome}.html", respostas[1].content)


def capturar_ementa_individual() -> None:
    """Capture a ementa da primeira linha cortada do ``results_normal_page_01.html`` gravado."""
    dest = samples_dir_for("tjpr", "cjsg")
    html = (dest / "results_normal_page_01.html").read_text(encoding="utf-8")
    pedir_pelo_raspador = requisitar_pelo_raspador(jus.scraper("tjpr"))

    def pedir(method: str, url: str, **kwargs):
        resp = pedir_pelo_raspador(method, url, **kwargs)
        dump(dest / "ementa_completa.html", resp.content)
        return resp

    primeira = ementas_cortadas(html, incluir_corte_idh=False)[0]
    get_ementa_completa(pedir, "exibirTextoCompleto", primeira.id_registro, "dano moral")


def _classify(url: str, kind: str, scenario: str, page_counter: dict[str, int]) -> str | None:
    """Pick the filename to use for the given response, or ``None`` to skip."""
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    action = (params.get("actionType") or [""])[0]

    if kind == "GET" and not action:
        return "home.html"

    if kind == "POST" and action == "pesquisar":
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

    # Typical: 2-page pagination.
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
    elif sys.argv[1:] == ["ementas"]:
        capturar_ementas()
    elif sys.argv[1:] == ["busca_no_inteiro_teor"]:
        capturar_busca_no_inteiro_teor()
    elif sys.argv[1:] == ["numero"]:
        capturar_numero()
    elif sys.argv[1:] == ["extinto_ta"]:
        capturar_extinto_ta()
    else:
        main()
        capturar_ementa_individual()
        capturar_ementas()
        capturar_inteiro_teor()
        capturar_busca_no_inteiro_teor()
        capturar_extinto_ta()
        capturar_numero()
