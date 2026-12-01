"""Capture cjsg samples for TJPE.

Run from repo root::

    python -m tests.fixtures.capture.tjpe              # todos os cenários
    python -m tests.fixtures.capture.tjpe monocraticas # só os cenários citados
    python -m tests.fixtures.capture.tjpe relator_invalido
    python -m tests.fixtures.capture.tjpe data_julgamento
    python -m tests.fixtures.capture.tjpe eletronico
    python -m tests.fixtures.capture.tjpe um_documento

Saves raw HTML/XML responses under ``tests/tjpe/samples/cjsg/``. TJPE's
flow is JSF/RichFaces-based and spans **three different XHTML endpoints**
under ``/consultajurisprudenciaweb/xhtml/consulta/``:

- ``consulta.xhtml`` — initial GET (extracts ``ViewState``) and search POST.
  When the user picks ``tipo_decisao="todos"`` the POST returns the
  *escolha* page (a chooser between Acordaos and Decisoes Monocraticas).
  When a single ``tipo_decisao`` is selected, the POST returns the
  results page directly.
- ``escolhaResultado.xhtml`` — POST that picks one of the result types
  and returns the first results page (only used when escolha is shown).
- ``resultado.xhtml`` — AJAX POST (``AJAXREQUEST=_viewRoot``) that paginates
  to page N. The response is RichFaces XML wrapping the result HTML inside
  a ``<![CDATA[...]]>`` block.

Scenarios (the first three per the umbrella issue, #197):

- **escolha** — 4 chamadas (GET + POST consulta=escolha + POST escolha
  + AJAX page 2). Files: ``step_01_consulta.html``, ``step_02_escolha.html``,
  ``step_03_resultado.html``, ``step_04_pagina_02.xml``.
- **simples** — 3 chamadas (GET + POST consulta=results + AJAX page 2).
  Files (reusam ``step_01_consulta.html`` do escolha):
  ``simples_resultado.html``, ``simples_pagina_02.xml``.
- **no_results** — 2 chamadas (GET + POST consulta com 0 docs). File:
  ``no_results.html``.
- **monocraticas** — 3 chamadas (GET + POST consulta=results + AJAX
  page 2), com ``tipo_decisao="monocraticas"``. O bloco de cada decisão
  não traz ``Ementa``: traz ``Data da Publicação`` e ``Decisão``. Files:
  ``monocraticas_resultado.html``, ``monocraticas_pagina_02.xml``.

- **relator_invalido** — 2 chamadas (GET + POST consulta com um relator que
  o dropdown não tem). O portal devolve o formulário com a mensagem de
  validação do JSF. File: ``relator_invalido.html``, gravado só depois de
  conferido (:func:`capture_relator_invalido`).

- **data_julgamento** — 2 chamadas (GET + POST consulta com termo, data de
  julgamento e meio eletrônico). O portal devolve a página de resultados. File:
  ``data_julgamento_resultado.html``, gravado só depois de conferido
  (:func:`capture_data_julgamento`).

- **eletronico** — 3 chamadas (GET + POST consulta com
  ``meio_tramitacao="ELETRONICO"`` + AJAX page 2): a segunda das duas buscas
  que o raspador faz sem meio. Files: ``eletronico_resultado.html``,
  ``eletronico_pagina_02.xml``, gravados só depois de conferidos
  (:func:`capture_eletronico`).

- **um_documento** — 3 chamadas (GET + POST consulta=escolha + POST
  escolha), com ``tipo_decisao="todos"``: a escolha traz "Nenhum documento
  encontrado" nos acórdãos e o link no singular, "1 documento encontrado",
  nas monocráticas. Files: ``um_documento_escolha.html``,
  ``um_documento_resultado.html``, gravados só depois de conferidos
  (:func:`capture_um_documento`).

The capture installs a response hook on the scraper's ``Session`` and
classifies each response by URL path + HTTP method + scenario. Samples are
byte-identical to what the live backend served.
"""
from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from datetime import date
from urllib.parse import urlparse

import pandas as pd
import requests

import juscraper as jus
from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.courts.tjpe.download import (
    extract_total_docs,
    is_results_page,
    step1_get_session,
    step2_post_search,
    step3_choose_tipo,
)
from juscraper.courts.tjpe.parse import cjsg_parse
from juscraper.courts.tjpe.schemas import InputCJSGTJPE

from ._util import dump, request_fn_da_sessao, resposta_recusada, samples_dir_for

logger = logging.getLogger(__name__)

# Cenário -> (pesquisa, kwargs do ``cjsg``), na ordem em que rodam.
# Todos rodam com ``meio_tramitacao="FISICO"`` (ver ``main``).
CENARIOS: dict[str, tuple[str, dict]] = {
    # escolha: tipo_decisao="todos" forces the chooser page (4 calls).
    "escolha": ("dano moral", {"paginas": range(1, 3), "tipo_decisao": "todos"}),
    # simples: default tipo_decisao="acordaos" skips the chooser (3 calls).
    "simples": ("dano moral", {"paginas": range(1, 3)}),
    # no_results: improbable term yields 0 documents (2 calls; AJAX skipped).
    "no_results": ("juscraperprobeztzeroxyz", {"paginas": 1}),
    # monocraticas: só a caixa das monocráticas, sem escolha (3 calls).
    "monocraticas": ("dano moral", {"paginas": range(1, 3), "tipo_decisao": "monocraticas"}),
}


def _proxima_pagina_ajax(counters: dict[str, int]) -> int:
    """Número da página da próxima resposta AJAX (a 1ª é a 2ª página)."""
    counters["ajax"] = counters.get("ajax", 0) + 1
    return counters["ajax"] + 1


def _classify_escolha(method: str, path: str, counters: dict[str, int]) -> str | None:
    if method == "GET" and path == "consulta.xhtml":
        return "step_01_consulta.html"
    if method != "POST":
        return None
    if path == "consulta.xhtml":
        return "step_02_escolha.html"
    if path == "escolhaResultado.xhtml":
        return "step_03_resultado.html"
    if path == "resultado.xhtml":
        page_num = _proxima_pagina_ajax(counters)
        # GET=01, POST=02, escolha=03, AJAX=04+
        return f"step_{page_num + 2:02d}_pagina_{page_num:02d}.xml"
    return None


def _classify(
    method: str,
    url: str,
    scenario: str,
    counters: dict[str, int],
) -> str | None:
    """Pick the filename for a given response, or ``None`` to skip."""
    path = urlparse(url).path.rsplit("/", 1)[-1]

    if scenario == "escolha":
        return _classify_escolha(method, path, counters)
    # Nos demais cenários, o GET de consulta.xhtml reusa o
    # step_01_consulta.html do escolha; não é regravado.
    if method != "POST":
        return None
    if path == "consulta.xhtml":
        return "no_results.html" if scenario == "no_results" else f"{scenario}_resultado.html"
    if path == "resultado.xhtml" and scenario != "no_results":
        return f"{scenario}_pagina_{_proxima_pagina_ajax(counters):02d}.xml"
    return None


def _busca(session: requests.Session, pesquisa: str, **filtros: str) -> Callable[[], tuple[str, str]]:
    """O POST de busca em ``consulta.xhtml`` (``step2_post_search``), com o formulário já aberto na ``session``."""
    request_fn = request_fn_da_sessao(session)
    search_html, viewstate = step1_get_session(request_fn)
    inp = InputCJSGTJPE.model_validate({"pesquisa": pesquisa, **filtros})
    return lambda: step2_post_search(request_fn, viewstate, inp, search_html)


def capture_relator_invalido() -> None:
    """Grava ``relator_invalido.html``: o formulário com a mensagem de validação do JSF.

    Um relator que o dropdown não tem volta como
    ``formPesquisaJurisprudencia:selectRelator: Erro de validação: informação
    inválida.`` (01/12/2026). A página só é gravada se o raspador a recusa
    com ``BuscaRecusadaError``.

    Raises:
        RuntimeError: O raspador aceita a resposta; nada é gravado.
    """
    session = jus.scraper("tjpe").session
    buscar = _busca(session, "", relator="Relator Inexistente")
    html = resposta_recusada(session, "[tjpe] relator inexistente", buscar, BuscaRecusadaError)
    dump(samples_dir_for("tjpe", "cjsg") / "relator_invalido.html", html)
    logger.info("[tjpe/relator_invalido] -> relator_invalido.html")


def _conferir_eletronico(html: str, onde: str) -> pd.DataFrame:
    """As decisões lidas da página da busca eletrônica; levanta se alguma não é eletrônica ou se não há nenhuma."""
    df = cjsg_parse([html])
    if df.empty or set(df["meio_tramitacao"]) != {"ELETRONICO"}:
        meios = set(df["meio_tramitacao"]) if "meio_tramitacao" in df else set()
        raise RuntimeError(f"[tjpe] {onde}: {len(df)} decisões, meios {meios}; nada foi gravado")
    return df


#: Busca do cenário ``data_julgamento``: um dia com poucos acórdãos (27 em
#: 01/12/2026, os mesmos no navegador), todos numa página só de resultados.
DATA_JULGAMENTO = ("dano", date(2025, 1, 15))


def capture_data_julgamento() -> None:
    """Grava ``data_julgamento_resultado.html``: a busca com termo e data de julgamento.

    É a busca com ``meio_tramitacao="ELETRONICO"``, a segunda das duas que o
    raspador faz sem meio; a de ``"FISICO"`` responde "Nenhum documento
    encontrado" (01/12/2026). A página é conferida antes de ser gravada: é a
    de resultados, traz documentos, e cada decisão lida tem a data de
    julgamento do intervalo pedido e o meio eletrônico. De madrugada, a
    pesquisa do portal já respondeu "Nenhum documento encontrado" a essa
    busca (01/12/2026).

    Raises:
        RuntimeError: A resposta não passa na conferência; nada é gravado.
    """
    pesquisa, dia = DATA_JULGAMENTO
    texto_dia = dia.strftime("%d/%m/%Y")
    filtros = {"data_julgamento_inicio": texto_dia, "data_julgamento_fim": texto_dia, "meio_tramitacao": "ELETRONICO"}
    html, _ = _busca(jus.scraper("tjpe").session, pesquisa, **filtros)()
    total = extract_total_docs(html) if is_results_page(html) else None
    if not total:
        raise RuntimeError("[tjpe] a busca com data não trouxe a página de resultados; nada foi gravado")
    datas = set(_conferir_eletronico(html, "busca com data")["data_julgamento"])
    if datas != {dia}:
        raise RuntimeError(f"[tjpe] datas de julgamento fora do dia pedido: {datas}; nada foi gravado")
    dump(samples_dir_for("tjpe", "cjsg") / "data_julgamento_resultado.html", html.encode("utf-8"))
    logger.info("[tjpe/data_julgamento] -> data_julgamento_resultado.html (%s documentos)", total)


def capture_eletronico() -> None:
    """Grava ``eletronico_resultado.html`` e ``eletronico_pagina_02.xml``: "dano moral" só nos eletrônicos.

    É a segunda das duas buscas que o raspador faz sem ``meio_tramitacao``; a
    primeira, a dos físicos, é a do cenário ``simples``. Em 01/12/2026, a
    busca eletrônica contava "Documentos encontrados: 1000", e a sem meio
    trazia só os físicos. As duas páginas são conferidas antes de gravadas:
    a de resultados com documentos e a página 2 da paginação AJAX, com
    todas as decisões eletrônicas.

    Raises:
        RuntimeError: Uma página não passa na conferência; nada é gravado.
    """
    paginas = jus.scraper("tjpe").cjsg_download("dano moral", paginas=range(1, 3), meio_tramitacao="ELETRONICO")
    if len(paginas) != 2:
        raise RuntimeError(f"[tjpe] a busca eletrônica trouxe {len(paginas)} página(s), não 2; nada foi gravado")
    html, pagina_2 = paginas
    primeira = _conferir_eletronico(html, "página 1")
    segunda = _conferir_eletronico(pagina_2, "página 2")
    if set(primeira["processo"]) & set(segunda["processo"]):
        raise RuntimeError("[tjpe] a página 2 repete processos da página 1; nada foi gravado")
    pasta = samples_dir_for("tjpe", "cjsg")
    dump(pasta / "eletronico_resultado.html", html.encode("utf-8"))
    dump(pasta / "eletronico_pagina_02.xml", pagina_2.encode("utf-8"))
    logger.info("[tjpe/eletronico] -> eletronico_resultado.html, eletronico_pagina_02.xml")


#: Busca do cenário ``um_documento``: no dia, nenhum acórdão eletrônico e uma
#: monocrática só (01/12/2026).
UM_DOCUMENTO = ("inventário", date(2025, 1, 15))


def capture_um_documento() -> None:
    """Grava ``um_documento_escolha.html`` e ``um_documento_resultado.html``: um tipo com 1 documento.

    É a busca com ``tipo_decisao="todos"`` e ``meio_tramitacao="ELETRONICO"``.
    Na escolha, o portal escreve o link no singular, "1 documento encontrado"
    (01/12/2026); o cabeçalho da página de resultados continua no plural,
    "Documentos encontrados: 1". As páginas são conferidas pelo texto, sem
    os testes do raspador, antes de gravadas: a escolha com os acórdãos
    zerados e o link singular das monocráticas, e a página de resultados com
    a contagem 1 e uma decisão.

    Raises:
        RuntimeError: Uma página não passa na conferência; nada é gravado.
    """
    pesquisa, dia = UM_DOCUMENTO
    texto_dia = dia.strftime("%d/%m/%Y")
    filtros = {
        "data_julgamento_inicio": texto_dia,
        "data_julgamento_fim": texto_dia,
        "meio_tramitacao": "ELETRONICO",
        "tipo_decisao": "todos",
    }
    session = jus.scraper("tjpe").session
    escolha, viewstate = _busca(session, pesquisa, **filtros)()
    if escolha.count("1 documento encontrado</a>") != 1 or escolha.count("Nenhum documento encontrado") != 1:
        raise RuntimeError("[tjpe] a escolha não traz um tipo zerado e o outro com 1 documento; nada foi gravado")
    resultado, _ = step3_choose_tipo(request_fn_da_sessao(session), viewstate, escolha, "Decisões Monocráticas")
    if extract_total_docs(resultado) != 1 or len(cjsg_parse([resultado], tipo_decisao="monocraticas")) != 1:
        raise RuntimeError("[tjpe] a página de resultados não traz 1 documento; nada foi gravado")
    pasta = samples_dir_for("tjpe", "cjsg")
    dump(pasta / "um_documento_escolha.html", escolha.encode("utf-8"))
    dump(pasta / "um_documento_resultado.html", resultado.encode("utf-8"))
    logger.info("[tjpe/um_documento] -> um_documento_escolha.html, um_documento_resultado.html")


#: Cenários gravados fora do raspador, cada um com a sua conferência.
ESPECIAIS = {
    "relator_invalido": capture_relator_invalido,
    "data_julgamento": capture_data_julgamento,
    "eletronico": capture_eletronico,
    "um_documento": capture_um_documento,
}


def main() -> None:
    """Capture cjsg HTML/XML samples for TJPE.

    Sem argumentos, roda todos os cenários; com argumentos, só os citados.
    """
    pedidos = set(sys.argv[1:])
    if desconhecidos := pedidos - set(CENARIOS) - ESPECIAIS.keys():
        raise SystemExit(f"Cenário desconhecido: {sorted(desconhecidos)}")
    dest = samples_dir_for("tjpe", "cjsg")
    scraper = jus.scraper("tjpe")

    state: dict[str, str | None] = {"scenario": None}
    seen_files: set[str] = set()
    counters: dict[str, int] = {}

    def hook(resp, *args, **kwargs):
        scenario = state.get("scenario")
        if scenario is None:
            return resp
        method = (resp.request.method or "GET").upper()
        url = resp.request.url or ""
        filename = _classify(method, url, scenario, counters)
        if filename and filename not in seen_files:
            (dest / filename).write_bytes(resp.content)
            logger.info("[tjpe/%s] -> %s (%s bytes)", scenario, filename, len(resp.content))
            seen_files.add(filename)
        return resp

    def _reset_session():
        """Recreate the session and reinstall the hook.

        TJPE's JSF backend keeps server-side ViewState tied to the
        JSESSIONID cookie. Reusing a session across scenarios can carry
        forward filter state (notably the ``tipoDecisao`` checkboxes
        between escolha and simples) and corrupt the captured payloads.
        """
        scraper.session = requests.Session()
        scraper.session.headers.update({
            "User-Agent": "juscraper/0.1 (https://github.com/jtrecenti/juscraper)",
        })
        scraper.session.hooks["response"].append(hook)

    scraper.session.hooks["response"].append(hook)
    primeiro = True
    for scenario, (pesquisa, kwargs) in CENARIOS.items():
        if pedidos and scenario not in pedidos:
            continue
        if not primeiro:
            _reset_session()
        primeiro = False
        state["scenario"] = scenario
        counters.clear()
        # Sem meio, o raspador faria duas buscas, e a classificação conta uma.
        # As amostras gravadas antes de 01/12/2026 vieram da opção "Ambos",
        # que nessas buscas devolvia a mesma página (byte a byte, em "dano
        # moral") que ``"FISICO"``.
        df = scraper.cjsg(pesquisa, meio_tramitacao="FISICO", **kwargs)
        logger.info("[tjpe/%s] DataFrame columns: %s", scenario, list(df.columns))
        logger.info("[tjpe/%s] rows: %s", scenario, len(df))
    for nome, capturar in ESPECIAIS.items():
        if pedidos and nome not in pedidos:
            continue
        try:
            capturar()
        except RuntimeError as exc:
            if pedidos:
                raise
            logger.warning("[tjpe/%s] FAILED: %s", nome, exc)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
