"""Capture cjsg samples for TJPE.

Run from repo root::

    python -m tests.fixtures.capture.tjpe              # todos os cenários
    python -m tests.fixtures.capture.tjpe monocraticas # só os cenários citados
    python -m tests.fixtures.capture.tjpe relator_invalido
    python -m tests.fixtures.capture.tjpe data_julgamento
    python -m tests.fixtures.capture.tjpe eletronico
    python -m tests.fixtures.capture.tjpe um_documento
    python -m tests.fixtures.capture.tjpe todos

Saves raw HTML/XML responses under ``tests/tjpe/samples/cjsg/``. TJPE's
flow is JSF/RichFaces-based and spans **three different XHTML endpoints**
under ``/consultajurisprudenciaweb/xhtml/consulta/``:

- ``consulta.xhtml`` — initial GET (extracts ``ViewState``) and search POST.
  O raspador marca sempre os dois tipos, e o POST devolve a *escolha*
  (Acórdãos ou Decisões Monocráticas, com a contagem de cada um). Os
  samples ``simples_resultado.html`` e ``monocraticas_resultado.html``
  anteriores a 01/12/2026 vieram da busca de um tipo só, que devolvia a
  lista direto.
- ``escolhaResultado.xhtml`` — POST that picks one of the result types
  and returns the first results page (only used when escolha is shown).
- ``resultado.xhtml`` — AJAX POST (``AJAXREQUEST=_viewRoot``) that paginates
  to page N. The response is RichFaces XML wrapping the result HTML inside
  a ``<![CDATA[...]]>`` block.

Scenarios (the first three per the umbrella issue, #197):

- **escolha** — 4 chamadas (GET + POST consulta=escolha + POST escolha
  + AJAX page 2). Files: ``step_01_consulta.html``, ``step_02_escolha.html``,
  ``step_03_resultado.html``, ``step_04_pagina_02.xml``.
- **simples** — 4 chamadas (GET + POST consulta=escolha + POST escolha +
  AJAX page 2); só a lista e a página 2 são gravadas.
  Files (reusam ``step_01_consulta.html`` do escolha):
  ``simples_resultado.html``, ``simples_pagina_02.xml``.
- **no_results** — 2 chamadas (GET + POST consulta com 0 docs). File:
  ``no_results.html``.
- **monocraticas** — 4 chamadas (GET + POST consulta=escolha + POST
  escolha + AJAX page 2), com ``tipo_decisao="monocraticas"``. O bloco de cada decisão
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

- **escolha_teto** — 2 chamadas (GET + POST consulta com os dois tipos):
  a escolha de uma busca no teto de 1000 documentos, com "1.000 documentos
  encontrados". File: ``escolha_teto.html`` (:func:`capture_escolha_teto`).

- **janela** — 3 chamadas por tipo (GET + POST consulta com os dois tipos +
  POST escolha): um dia abaixo do teto, com acórdãos e uma monocrática
  ("1 documento encontrado", no singular). Files: ``escolha_janela.html``,
  ``janela_resultado.html`` e ``janela_monocraticas.html``
  (:func:`capture_janela`).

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

- **todos** — 4 chamadas (GET + POST consulta com os dois tipos + POST
  escolha dos acórdãos + POST escolha das monocráticas, com o ViewState da
  escolha): a segunda escolha na mesma sessão, como o raspador faz em
  ``tipo_decisao="todos"``. File: ``todos_monocraticas_mesma_sessao.html``
  (:func:`capture_todos`).

The capture installs a response hook on the scraper's ``Session`` and
classifies each response by URL path + HTTP method + scenario. Os cenários
de :data:`CENARIOS` gravam os bytes da resposta (``resp.content``), como o
portal os serviu. Os de :data:`ESPECIAIS` gravam o texto que o raspador lê
(``resp.text``, decodificado pelo ``apparent_encoding``), recodificado em
UTF-8.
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
    MAX_RESULTS,
    contagens_da_escolha,
    extract_total_docs,
    is_escolha_page,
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
    # simples: default tipo_decisao="acordaos", também pela escolha (4 calls).
    "simples": ("dano moral", {"paginas": range(1, 3)}),
    # no_results: improbable term yields 0 documents (2 calls; AJAX skipped).
    "no_results": ("juscraperprobeztzeroxyz", {"paginas": 1}),
    # monocraticas: a escolha com o botão das monocráticas (4 calls).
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
    # O raspador busca sempre com os dois tipos marcados: a busca responde com
    # a escolha (gravada só no ``escolha`` e no ``no_results``), e a lista do
    # tipo pedido vem do POST da escolha.
    if path == "consulta.xhtml":
        return "no_results.html" if scenario == "no_results" else None
    if path == "escolhaResultado.xhtml":
        return f"{scenario}_resultado.html"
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


def _filtros_do_dia(dia: date) -> dict[str, str]:
    """Filtros da busca eletrônica com data de julgamento só no ``dia``."""
    texto_dia = dia.strftime("%d/%m/%Y")
    return {"data_julgamento_inicio": texto_dia, "data_julgamento_fim": texto_dia, "meio_tramitacao": "ELETRONICO"}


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
    html, _ = _busca(jus.scraper("tjpe").session, pesquisa, **_filtros_do_dia(dia))()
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
    if not isinstance(paginas, list) or len(paginas) != 2:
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


def _escolha(session: requests.Session, pesquisa: str, **filtros: str) -> tuple[str, str, dict[str, int]]:
    """Abre a busca com os dois tipos marcados e devolve a escolha, o ViewState e a contagem de cada tipo.

    Raises:
        RuntimeError: A resposta não é a escolha; nada é gravado.
    """
    html, viewstate = _busca(session, pesquisa, tipo_decisao="todos", **filtros)()
    if not is_escolha_page(html):
        raise RuntimeError(f"[tjpe] a busca {pesquisa!r} {filtros} não devolveu a escolha; nada foi gravado")
    return html, viewstate, contagens_da_escolha(html)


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
    session = jus.scraper("tjpe").session
    escolha, viewstate = _busca(session, pesquisa, tipo_decisao="todos", **_filtros_do_dia(dia))()
    if escolha.count("1 documento encontrado</a>") != 1 or escolha.count("Nenhum documento encontrado") != 1:
        raise RuntimeError("[tjpe] a escolha não traz um tipo zerado e o outro com 1 documento; nada foi gravado")
    resultado, _ = step3_choose_tipo(request_fn_da_sessao(session), viewstate, escolha, "Decisões Monocráticas")
    if extract_total_docs(resultado) != 1 or len(cjsg_parse([resultado], tipo_decisao="monocraticas")) != 1:
        raise RuntimeError("[tjpe] a página de resultados não traz 1 documento; nada foi gravado")
    pasta = samples_dir_for("tjpe", "cjsg")
    dump(pasta / "um_documento_escolha.html", escolha.encode("utf-8"))
    dump(pasta / "um_documento_resultado.html", resultado.encode("utf-8"))
    logger.info("[tjpe/um_documento] -> um_documento_escolha.html, um_documento_resultado.html")


#: Busca do cenário ``escolha_teto``: em 01/12/2026, 1.000 acórdãos eletrônicos
#: de "dano moral" julgados em 2025 e nenhuma monocrática, embora só janeiro
#: tivesse 107 monocráticas.
ESCOLHA_TETO = ("dano moral", {"data_julgamento_inicio": "01/01/2025", "data_julgamento_fim": "31/12/2025"})


def capture_escolha_teto() -> None:
    """Grava ``escolha_teto.html``: a escolha da busca que chegou ao teto de :data:`MAX_RESULTS` documentos.

    É a busca dos eletrônicos. A página é conferida antes de gravada: os dois
    tipos somam exatamente o teto, e algum traz "1.000 documentos
    encontrados", com o ponto de milhar.

    Raises:
        RuntimeError: A resposta não passa na conferência; nada é gravado.
    """
    pesquisa, filtros = ESCOLHA_TETO
    html, _, contagens = _escolha(jus.scraper("tjpe").session, pesquisa, meio_tramitacao="ELETRONICO", **filtros)
    if sum(contagens.values()) != MAX_RESULTS or "1.000 documentos encontrados" not in html:
        raise RuntimeError(f"[tjpe] a escolha não está no teto: {contagens}; nada foi gravado")
    dump(samples_dir_for("tjpe", "cjsg") / "escolha_teto.html", html.encode("utf-8"))
    logger.info("[tjpe/escolha_teto] -> escolha_teto.html (%s)", contagens)


#: Busca do cenário ``janela``: em 01/12/2026, 4 acórdãos e 1 monocrática
#: físicos de "dano moral" julgados em 13/01/2010; o dia seguinte não tinha
#: documento.
JANELA = ("dano moral", date(2010, 1, 13))


def capture_janela() -> None:
    """Grava a escolha de um dia abaixo do teto e a lista de cada tipo dela.

    Files: ``escolha_janela.html``, ``janela_resultado.html`` (acórdãos) e
    ``janela_monocraticas.html``, cada lista numa sessão própria. São
    conferidas antes de gravadas: a escolha fica abaixo do teto, com os dois
    tipos e o singular "1 documento encontrado"; cada lista traz os
    documentos que a escolha contou, numa página só, físicos e, nos
    acórdãos, julgados no dia.

    Raises:
        RuntimeError: Uma página não passa na conferência; nada é gravado.
    """
    pesquisa, dia = JANELA
    texto_dia = dia.strftime("%d/%m/%Y")
    filtros = {"data_julgamento_inicio": texto_dia, "data_julgamento_fim": texto_dia, "meio_tramitacao": "FISICO"}
    paginas: dict[str, str] = {}
    for nome, rotulo in (("janela_resultado.html", "Acórdãos"), ("janela_monocraticas.html", "Decisões Monocráticas")):
        session = jus.scraper("tjpe").session
        escolha, viewstate, contagens = _escolha(session, pesquisa, **filtros)
        if not 0 < sum(contagens.values()) < MAX_RESULTS or 0 in contagens.values():
            raise RuntimeError(f"[tjpe] a janela não tem os dois tipos abaixo do teto: {contagens}; nada foi gravado")
        if "1 documento encontrado" not in escolha:
            raise RuntimeError(f"[tjpe] a janela não traz o singular: {contagens}; nada foi gravado")
        html, _ = step3_choose_tipo(request_fn_da_sessao(session), viewstate, escolha, rotulo)
        df = cjsg_parse([html])
        if not is_results_page(html) or extract_total_docs(html) != contagens[rotulo] or len(df) != contagens[rotulo]:
            raise RuntimeError(
                f"[tjpe] a lista de {rotulo} não traz os {contagens[rotulo]} documentos; nada foi gravado"
            )
        datas = set(df["data_julgamento"]) if "data_julgamento" in df else set()
        if set(df["meio_tramitacao"]) != {"FISICO"} or (rotulo == "Acórdãos" and datas != {dia}):
            raise RuntimeError(f"[tjpe] a lista de {rotulo} saiu do filtro: {datas}; nada foi gravado")
        paginas["escolha_janela.html"] = escolha
        paginas[nome] = html
    pasta = samples_dir_for("tjpe", "cjsg")
    for nome, html in paginas.items():
        dump(pasta / nome, html.encode("utf-8"))
    logger.info("[tjpe/janela] -> %s", ", ".join(paginas))


def capture_todos() -> None:
    """Grava a lista das monocráticas escolhida na mesma sessão, depois da dos acórdãos (``tipo_decisao="todos"``).

    O raspador escolhe o segundo tipo com o ViewState da página de escolha,
    depois de abrir a lista do primeiro. File:
    ``todos_monocraticas_mesma_sessao.html``, gravado só depois de conferido:
    a escolha do dia de :data:`JANELA` traz os dois tipos abaixo do teto, a
    lista dos acórdãos vem primeiro, e a das monocráticas, pedida na mesma
    sessão, traz os documentos que a escolha contou, sem bloco de acórdão.

    Raises:
        RuntimeError: Uma página não passa na conferência; nada é gravado.
    """
    pesquisa, dia = JANELA
    texto_dia = dia.strftime("%d/%m/%Y")
    filtros = {"data_julgamento_inicio": texto_dia, "data_julgamento_fim": texto_dia, "meio_tramitacao": "FISICO"}
    session = jus.scraper("tjpe").session
    request_fn = request_fn_da_sessao(session)
    escolha, viewstate, contagens = _escolha(session, pesquisa, **filtros)
    if not 0 < sum(contagens.values()) < MAX_RESULTS or 0 in contagens.values():
        raise RuntimeError(f"[tjpe] a janela não tem os dois tipos abaixo do teto: {contagens}; nada foi gravado")
    listas: dict[str, pd.DataFrame] = {}
    html = ""
    for rotulo in ("Acórdãos", "Decisões Monocráticas"):
        html, _ = step3_choose_tipo(request_fn, viewstate, escolha, rotulo)
        listas[rotulo] = df = cjsg_parse([html], tipo_decisao="todos")
        if extract_total_docs(html) != contagens[rotulo] or len(df) != contagens[rotulo]:
            raise RuntimeError(
                f"[tjpe] a lista de {rotulo} não traz os {contagens[rotulo]} documentos; nada foi gravado"
            )
    if listas["Decisões Monocráticas"]["decisao"].isna().any() or "acordao" in listas["Decisões Monocráticas"]:
        raise RuntimeError("[tjpe] a segunda escolha não devolveu só monocráticas; nada foi gravado")
    dump(samples_dir_for("tjpe", "cjsg") / "todos_monocraticas_mesma_sessao.html", html.encode("utf-8"))
    logger.info("[tjpe/todos] -> todos_monocraticas_mesma_sessao.html (%s)", contagens)


#: Cenários gravados fora do raspador, cada um com a sua conferência.
ESPECIAIS = {
    "todos": capture_todos,
    "escolha_teto": capture_escolha_teto,
    "janela": capture_janela,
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
