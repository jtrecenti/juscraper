"""Capture cjsg samples for TJRR.

Run from repo root::

    python -m tests.fixtures.capture.tjrr

Saves raw HTML/XML responses under ``tests/tjrr/samples/cjsg/``. TJRR's
flow is JSF/PrimeFaces-based and *every* request hits the same URL
(``/index.xhtml``); requests are differentiated by HTTP method and body
shape:

- ``step_01_consulta.html`` — initial GET (extracts ``ViewState`` and the
  dynamic component IDs the JSF backend renders for the search form).
- ``step_02_search.html`` — POST with the form-urlencoded body that
  carries the search ``pesquisa`` and ``ViewState`` (returns HTML with
  page 1 results inline).
- ``step_03_pagina_02.xml`` — partial-response POST with
  ``javax.faces.partial.ajax=true`` that pages the acórdãos table
  (``dataTablePesquisa``) forward; the response is XML wrapping the
  result HTML inside a ``<![CDATA[...]]>`` block.
- ``step_04_pagina_02_monocraticas.xml`` — the same AJAX POST for the
  decisões monocráticas table (``dataTablePesquisa2``), which has its own
  paginator and is paged alongside the first (issue #319).
- ``single_page.html`` — POST whose hits fit on one page (no AJAX
  follow-up).
- ``no_results.html`` — POST that yields zero hits.
- ``relator_ajax.xml`` — com ``relator``, a resposta ao AJAX do ``change``
  de ``menuinicial:relatorList``, que guarda a seleção no servidor. A busca
  filtrada que vem depois não é gravada: o contrato usa ``no_results.html``,
  e o teste ao vivo confere as linhas. Só este cenário roda com
  ``python -m tests.fixtures.capture.tjrr relator``.
- ``inteiro_teor_com_quebras.html`` — a busca pelo processo
  0801611-50.2016.8.23.0010, de 2018, cujo inteiro teor separa as linhas com
  ``<br>``, como os acórdãos de 2015 a 2025; os de 2026 dos outros samples
  vêm sem ``<br>``. O inteiro teor fica sem corte, e
  ``tests/tjrr/test_cjsg_inteiro_teor.py`` confere que ele vai até a
  assinatura do relator (#1326). Só este cenário roda com
  ``python -m tests.fixtures.capture.tjrr inteiro_teor``.
- ``turma_recursal.html`` — "dano" na Turma Recursal, julgado de 01 a
  15/10/2025. Só este cenário roda com
  ``python -m tests.fixtures.capture.tjrr turma_recursal``.
- ``pdf_monocratica_tabchange.xml`` — com ``diretorio``, a resposta ao AJAX
  ``tabChange`` do acordeão "INTEIRO TEOR" de uma monocrática, com a URL do
  PDF nos ``args`` do PrimeFaces. O PDF, com os nomes das partes, não é
  gravado; os testes usam um PDF falso. Só este cenário roda com
  ``python -m tests.fixtures.capture.tjrr pdf_monocratica``.

The capture installs a response hook on the scraper's ``Session`` and
classifies each response by ``method`` + ``scenario`` + body content.
Samples are byte-identical to what the live backend served.
"""
from __future__ import annotations

import logging
import re
import sys
import tempfile

import juscraper as jus
from juscraper.courts.tjrr.download import RESULTS_PER_PAGE

from ._util import dump, samples_dir_for, sessao_de_captura

logger = logging.getLogger(__name__)


def _classify(
    method: str,
    body_text: str,
    scenario: str,
    counters: dict[str, int],
) -> str | None:
    """Pick the filename for a given response, or ``None`` to skip."""
    if method == "GET":
        return "step_01_consulta.html"

    if method != "POST":
        return None

    is_ajax = "javax.faces.partial.ajax=true" in body_text
    if is_ajax:
        # Each page 2+ issues one AJAX call per results table: acórdãos
        # (``dataTablePesquisa``) and monocráticas (``dataTablePesquisa2``).
        # The page number comes from the absolute ``_first`` offset.
        counters["ajax"] = counters.get("ajax", 0) + 1
        step_num = counters["ajax"] + 2  # GET=01, POST inicial=02, AJAX=03+
        match = re.search(r"dataTablePesquisa(2?)_first=(\d+)", body_text)
        if scenario != "typical" or not match:
            # AJAX in non-typical scenarios is unexpected (paginas=1).
            return None
        page_num = int(match.group(2)) // RESULTS_PER_PAGE + 1
        suffix = "_monocraticas" if match.group(1) else ""
        return f"step_{step_num:02d}_pagina_{page_num:02d}{suffix}.xml"

    # Initial POST.
    if scenario == "typical":
        return "step_02_search.html"
    return f"{scenario}.html"


def _classificar_relator(_method: str, body_text: str) -> str | None:
    """No cenário do relator, só o AJAX da seleção é gravado.

    O formulário fica o de ``step_01_consulta.html``, e a busca filtrada, que
    o contrato troca por ``no_results.html``, não é gravada.
    """
    return "relator_ajax.xml" if "javax.faces.source=menuinicial%3ArelatorList" in body_text else None


def _classificar_turma_recursal(method: str, body_text: str) -> str | None:
    """No cenário da Turma Recursal, só o POST da busca é gravado."""
    return "turma_recursal.html" if method == "POST" and "javax.faces.partial.ajax=true" not in body_text else None


def _classificar_inteiro_teor(method: str, body_text: str) -> str | None:
    """No cenário do inteiro teor, só o POST da busca é gravado; o formulário fica o de ``step_01_consulta.html``."""
    if method == "POST" and "javax.faces.partial.ajax=true" not in body_text:
        return "inteiro_teor_com_quebras.html"
    return None


def _classificar_pdf_monocratica(_method: str, body_text: str) -> str | None:
    """No cenário do PDF da monocrática, só a resposta ao ``tabChange`` do acordeão é gravada."""
    return "pdf_monocratica_tabchange.xml" if "javax.faces.behavior.event=tabChange" in body_text else None


def _corpo_do_pedido(body: bytes | str | None) -> str:
    if isinstance(body, bytes):
        return body.decode("utf-8", errors="replace")
    return str(body or "")


def _cenario_avulso() -> str | None:
    """O cenário de :data:`_AVULSOS` pedido na linha de comando, que roda sozinho, ou ``None`` para a captura comum."""
    argumentos = sys.argv[1:]
    if argumentos and (len(argumentos) > 1 or argumentos[0] not in _AVULSOS):
        sys.exit(f"uso: python -m tests.fixtures.capture.tjrr [{' | '.join(_AVULSOS)}], não {' '.join(argumentos)!r}")
    return argumentos[0] if argumentos else None


def _capturar_relator(scraper) -> None:
    df = scraper.cjsg(
        "dano moral",
        paginas=1,
        relator=["ALMIRO PADILHA"],
        data_julgamento_inicio="01/01/2025",
        data_julgamento_fim="30/06/2025",
    )
    logger.info("[tjrr/relator] relatores: %s", sorted(set(df["relator"])))


def _capturar_inteiro_teor(scraper) -> None:
    df = scraper.cjsg("", paginas=1, numero_processo="0801611-50.2016.8.23.0010")
    logger.info("[tjrr/inteiro_teor] linhas: %s; com inteiro_teor: %s", len(df), df["inteiro_teor"].notna().sum())


def _capturar_turma_recursal(scraper) -> None:
    df = scraper.cjsg(
        "dano",
        paginas=1,
        orgao_julgador="Turma Recursal",
        data_julgamento_inicio="01/10/2025",
        data_julgamento_fim="15/10/2025",
    )
    logger.info("[tjrr/turma_recursal] linhas: %s; órgãos: %s", len(df), sorted(set(df["orgao_julgador"])))


def _capturar_pdf_monocratica(scraper) -> None:
    with tempfile.TemporaryDirectory() as pasta:
        df = scraper.cjsg("", paginas=1, numero_processo="0841925-57.2024.8.23.0010", diretorio=pasta)
        logger.info("[tjrr/pdf_monocratica] PDFs: %s", df["caminho_inteiro_teor"].notna().sum())


# Os cenários que rodam sozinhos, pelo nome na linha de comando: o classificador
# das respostas e a busca de cada um.
_AVULSOS = {
    "relator": (_classificar_relator, _capturar_relator),
    "turma_recursal": (_classificar_turma_recursal, _capturar_turma_recursal),
    "inteiro_teor": (_classificar_inteiro_teor, _capturar_inteiro_teor),
    "pdf_monocratica": (_classificar_pdf_monocratica, _capturar_pdf_monocratica),
}


def main() -> None:
    """Capture cjsg HTML/XML samples for TJRR."""
    avulso = _cenario_avulso()
    dest = samples_dir_for("tjrr", "cjsg")
    scraper = jus.scraper("tjrr")

    state: dict = {"scenario": None}
    seen_files: set[str] = set()
    counters: dict[str, int] = {}

    def hook(resp, *_args, **_kwargs):
        scenario = state.get("scenario")
        if scenario is None:
            return resp
        method = (resp.request.method or "GET").upper()
        body_text = _corpo_do_pedido(resp.request.body)
        if scenario in _AVULSOS:
            filename = _AVULSOS[scenario][0](method, body_text)
        else:
            filename = _classify(method, body_text, scenario, counters)
        if filename and filename not in seen_files:
            dump(dest / filename, resp.content)
            logger.info("[tjrr/%s] -> %s", scenario, filename)
            seen_files.add(filename)
        return resp

    def _install_hook():
        scraper.session.hooks["response"].append(hook)

    def _reset_session():
        """Recreate the session and reinstall the hook.

        TJRR's JSF backend retains state across requests in a single
        session (cookies + server-side ``ViewState`` cache); switching
        scenarios on the same session can leak filter state — most
        notably, the date filter for ``no_results`` was being silently
        ignored after a ``single_page`` search ran first.
        """
        scraper.session = sessao_de_captura()
        _install_hook()

    _install_hook()

    if avulso:
        state["scenario"] = avulso
        _AVULSOS[avulso][1](scraper)
        return

    # Typical: 2-page pagination (GET + POST initial + 1 AJAX per table).
    state["scenario"] = "typical"
    counters.clear()
    df = scraper.cjsg("dano moral", paginas=range(1, 3))
    logger.info("[tjrr/typical] DataFrame columns: %s", list(df.columns))
    logger.info("[tjrr/typical] rows: %s", len(df))

    # Single page: query whose hits fit in one page.
    _reset_session()
    state["scenario"] = "single_page"
    counters.clear()
    df = scraper.cjsg("usucapiao", paginas=1)
    logger.info("[tjrr/single_page] rows: %s", len(df))

    # Zero hits. Two TJRR quirks make this tricky: (1) common terms
    # (e.g. "dano moral") bypass the date filter and return the default
    # catalogue; (2) unknown terms alone fall back to "all acórdãos"
    # without respecting the search either. Combining an improbable
    # term *and* an impossible future date range is what reliably
    # yields an empty result set — but only on a fresh session
    # (see ``_reset_session`` above).
    _reset_session()
    state["scenario"] = "no_results"
    counters.clear()
    df = scraper.cjsg(
        "juscraperprobeztzeroxyz",
        paginas=1,
        data_julgamento_inicio="01/01/2099",
        data_julgamento_fim="31/12/2099",
    )
    logger.info("[tjrr/no_results] rows: %s (expected 0)", len(df))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
