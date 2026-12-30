"""Capture cjsg samples for TJMG.

Run from repo root::

    uv pip install -e ".[captcha]"    # txtcaptcha, required for live captcha decoding
    python -m tests.fixtures.capture.tjmg
    python -m tests.fixtures.capture.tjmg teto   # only the two cap samples
    python -m tests.fixtures.capture.tjmg sem_palavras   # only the form's refusal
    python -m tests.fixtures.capture.tjmg inteiro_teor   # only the full-text samples
    python -m tests.fixtures.capture.tjmg numero   # only the search by case number

Saves raw responses for the four endpoints TJMG hits per ``cjsg`` call:

- ``form_acordao.html`` — GET ``formEspelhoAcordao.do`` (initial form).
- ``captcha.png`` — GET ``captcha.svl`` (5-digit numeric captcha image).
- ``dwr_validate.txt`` — POST DWR plaintext validating the decoded
  captcha (server flags the session as captcha-validated; subsequent
  searches in the same session reuse the flag).
- ``results_normal_page_NN.html`` — typical multi-page scenario.
- ``single_page.html`` — single-page scenario.
- ``no_results.html`` — zero-hit scenario.
- ``erro_ora.html`` — search without a date filter answered with
  ``ORA-20000 ... DRG-10599`` instead of results (seen on 15/11/2026); only
  saved when the portal answers with that error and HTTP 200 (:func:`gancho_de_gravacao`).
- ``muitos_resultados.html`` — a common search with too many hits (11,170;
  1,905 are still listed): the portal answers "Sua pesquisa encontrou muitos
  resultados (N) e não pode ser exibida" instead of results.
- ``categorizada.html`` — "Resultado da busca (Categorizada)": with
  repetitive-appeal rulings among the hits, the portal lists only the count
  per category, with a link to each category's list.
- ``categorizada_repetitivos.html`` — the repetitive-appeal list
  (``listaClasse=600``) that ``cjsg_download`` follows from that page.
- ``categorizada_acordaos_page_NN.html`` — the other rulings
  (``excluirRepetitivos=true``), pages 1 and 2.
- ``teto_listada.html`` and ``teto_recusada.html`` — the two sides of the
  cap of the common search (``MAX_RESULTS`` in ``tjmg/download.py``): "dano
  moral" from 04/02 to 27/02/2025 is listed (4,927 hits on 30/11/2026), and
  from 03/02 to 27/02/2025 it is refused with "muitos resultados (5.090)".
- ``sem_palavras.html`` — a search with a judgment date and no words: the
  form comes back with "Informe o(a) Critério de pesquisa "palavras". ..."
  (``p.erro``). The scraper refuses it in the schema, so the capture calls
  the download module directly (:func:`capture_sem_palavras`).
- ``espelho_acordao.html`` — the ruling's own page, uncut: the first hit of
  the ``typical`` search, with the "Inteiro Teor PDF" button and the whole text.
- ``../inteiro_teor/acordao.pdf`` — the PDF behind that button, asked for
  without a session; ``dump`` swaps it for a fictitious one, since it names
  the parties.
- ``acordao_nao_encontrado.html`` — the same route with an unknown key: the
  search form with "Acórdão não encontrado.", saved without the ``<option>``
  lists of the form, which take 800 KB.

- ``numero_varios.html``, ``numero_um.html`` and ``numero_inexistente.html`` —
  the three answers of the search by case number: the list, the ruling's own
  page (saved without the full text) and the form with "Acórdão não
  encontrado." (saved without the ``<option>`` lists).

The PNG sample stored is the *real* captcha bytes captured live (per the
project rule "samples sempre do backend real"). Decoding inside pytest
is mocked out — the pytest contracts use the ``txtcaptcha_falso`` fixture.
Capture, however, runs against the real backend and needs the real
``txtcaptcha`` installed locally (the optional ``[captcha]`` extra).
"""
from __future__ import annotations

import logging
import re
import sys
import time
from collections.abc import Callable
from html import unescape
from pathlib import Path
from urllib.parse import urljoin

import requests

import juscraper as jus
from juscraper.core.download import tem_cabecalho_pdf
from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.courts.tjmg import download as tjmg_download
from juscraper.courts.tjmg.acordao import INTEIRO_TEOR_URL, parametros_do_pdf
from juscraper.courts.tjmg.numero import NUMERO_URL
from juscraper.courts.tjmg.parse import TJMGBuscaSemListaError
from juscraper.courts.tjmg.schemas import InputCJSGTJMG
from tests.tjmg._helpers import TAMANHO_DOS_SAMPLES

from ._util import dump, request_fn_da_sessao, respostas_da_sessao, samples_dir_for

logger = logging.getLogger(__name__)


def _classify(
    url: str,
    method: str,
    scenario: str,
    counters: dict[str, int],
) -> str | None:
    """Pick the filename for a given response, or ``None`` to skip."""
    if "formEspelhoAcordao.do" in url:
        return "form_acordao.html"
    if "captcha.svl" in url:
        return "captcha.png"
    if ".dwr" in url and method == "POST":
        return "dwr_validate.txt"
    if "pesquisaPalavrasEspelhoAcordao.do" in url:
        return _classify_search(url, scenario, counters)
    return None


def _classify_search(url: str, scenario: str, counters: dict[str, int]) -> str:
    """Filename of a search page; the categorized lists are told apart by their link parameter."""
    if "listaClasse=600" in url:
        return "categorizada_repetitivos.html"
    if "excluirRepetitivos=true" in url:
        counters["acordaos"] = counters.get("acordaos", 0) + 1
        return f"categorizada_acordaos_page_{counters['acordaos']:02d}.html"
    if scenario == "typical":
        counters["search"] = counters.get("search", 0) + 1
        return f"results_normal_page_{counters['search']:02d}.html"
    return f"{scenario}.html"


def gancho_de_gravacao(
    dest: Path, state: dict, seen_files: set[str], counters: dict[str, int]
) -> Callable[..., requests.Response]:
    """O gancho de resposta da sessão: grava em ``dest`` cada arquivo do cenário em ``state["scenario"]`` uma vez.

    Só grava resposta com HTTP 200: o gancho vê também as tentativas que o
    raspador repete (503, por exemplo), que tomariam o nome do arquivo e
    avançariam a contagem das páginas. ``erro_ora.html`` precisa ainda do erro
    do banco (``ORA-20000``), que veio com HTTP 200 em 15/11/2026; em
    21/12/2026, a mesma busca sem data respondeu "muitos resultados", com HTTP
    200, e o erro não se repetiu.
    """

    def hook(resp: requests.Response, *_args: object, **_kwargs: object) -> requests.Response:
        scenario = state.get("scenario")
        if scenario is None or resp.status_code != 200:
            return resp
        method = (resp.request.method or "GET").upper()
        filename = _classify(resp.url, method, scenario, counters)
        if filename == "erro_ora.html" and b"ORA-20000" not in resp.content:
            return resp
        if filename and filename not in seen_files:
            dump(dest / filename, resp.content)
            logger.info("[tjmg/%s] -> %s", scenario, filename)
            seen_files.add(filename)
        return resp

    return hook


def main() -> None:
    """Capture cjsg samples for TJMG."""
    dest = samples_dir_for("tjmg", "cjsg")
    scraper = jus.scraper("tjmg")

    state: dict = {"scenario": None}
    seen_files: set[str] = set()
    counters: dict[str, int] = {}
    scraper.session.hooks["response"].append(gancho_de_gravacao(dest, state, seen_files, counters))

    if sys.argv[1:] == ["teto"]:
        # Only the two search pages: the session samples (form, captcha, DWR) stay as they are.
        seen_files.update({"form_acordao.html", "captcha.png", "dwr_validate.txt"})
    else:
        _capture_searches(scraper, state, counters)
    _capture_teto(scraper, state)
    if not sys.argv[1:]:
        capture_sem_palavras()
        capture_inteiro_teor()
        capture_numero()


def capture_sem_palavras() -> None:
    """Grava ``sem_palavras.html``: a recusa do formulário à busca sem palavras, com data de julgamento.

    O schema do raspador recusa ``pesquisa`` vazia antes do captcha; a captura
    chama o download do módulo, que confere a página (``levantar_se_sem_lista``
    levanta :class:`BuscaRecusadaError` com a mensagem do formulário) antes de
    ela ser gravada. A data mostra que ela não basta ao formulário.

    Raises:
        RuntimeError: O portal listou acórdãos ou respondeu outra coisa; nada é gravado.
    """
    session = jus.scraper("tjmg").session
    try:
        with respostas_da_sessao(session) as respostas:
            # ``model_construct``: o schema recusaria a ``pesquisa`` vazia que a captura quer gravar.
            tjmg_download.cjsg_download(
                InputCJSGTJMG.model_construct(
                    pesquisa="",
                    paginas=1,
                    tamanho_pagina=TAMANHO_DOS_SAMPLES,
                    data_julgamento_inicio="01/01/2025",
                    data_julgamento_fim="31/01/2025",
                ),
                sleep_time=0,
                request_fn=request_fn_da_sessao(session),
                session=session,
            )
    except BuscaRecusadaError as recusa:
        dump(samples_dir_for("tjmg", "cjsg") / "sem_palavras.html", respostas[-1].content)
        logger.info("[tjmg/sem_palavras] -> sem_palavras.html (%r)", recusa.mensagem_do_portal)
        return
    raise RuntimeError("[tjmg/sem_palavras] o portal aceitou a busca sem palavras; nada foi gravado")


_LINK_DO_ESPELHO = re.compile(r'<a href="([^"]+)"[^>]*class="linkListaEspelhoAcordaos"')
_OPCOES = re.compile(rb"<option\b.*?</option>\s*", re.DOTALL | re.IGNORECASE)


def capture_inteiro_teor() -> None:
    """Grava o espelho do primeiro acórdão da busca ``typical``, o PDF dele e a resposta à chave desconhecida.

    Raises:
        RuntimeError: A rota do PDF respondeu outra coisa; nada mais é gravado.
    """
    scraper = jus.scraper("tjmg")
    pagina = scraper.cjsg_download(
        "dano moral",
        paginas=1,
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
        data_julgamento_inicio="01/01/2025",
        data_julgamento_fim="31/01/2025",
    )
    id_acordao = scraper.cjsg_parse(pagina)["id_acordao"][0]
    link = _LINK_DO_ESPELHO.search(pagina[0])
    if link is None:
        raise RuntimeError("[tjmg/inteiro_teor] a lista veio sem o link do espelho")
    espelho = scraper.session.get(urljoin(tjmg_download.SEARCH_URL, unescape(link.group(1))), timeout=60)
    espelho.raise_for_status()
    dump(samples_dir_for("tjmg", "cjsg") / "espelho_acordao.html", espelho.content)

    ano, codigo, origem, _numero, *resto = id_acordao.split("-")
    desconhecido = "-".join([ano, codigo, origem, "999999", *resto])
    pdf, pagina_de_aviso = _pedir_pdf(id_acordao), _pedir_pdf(desconhecido)
    if not tem_cabecalho_pdf(pdf) or "Acórdão não encontrado".encode("iso-8859-1") not in pagina_de_aviso:
        raise RuntimeError(f"[tjmg/inteiro_teor] a rota do PDF mudou ({pdf[:60]!r}, {pagina_de_aviso[:60]!r})")
    dump(samples_dir_for("tjmg", "inteiro_teor") / "acordao.pdf", pdf)
    dump(samples_dir_for("tjmg", "cjsg") / "acordao_nao_encontrado.html", _OPCOES.sub(b"", pagina_de_aviso))
    logger.info("[tjmg/inteiro_teor] %s (%s bytes) e %s", id_acordao, len(pdf), desconhecido)


#: O número de cada resposta da pesquisa por número (29/12/2026): três acórdãos, um e nenhum.
NUMEROS = {
    "varios": "0002215-93.2017.8.13.0331",
    "um": "0214365-85.2013.8.13.0518",
    "inexistente": "0000001-00.2024.8.13.0000",
}
_INTEIRO_TEOR_DO_ESPELHO = re.compile(rb'(<div style="text-align: justify;">)\s*<br/><br/>.*?(</div>)', re.DOTALL)


def capture_numero() -> None:
    """Grava as três respostas da pesquisa por número, uma por número de ``NUMEROS``; um captcha serve às três."""
    dest = samples_dir_for("tjmg", "cjsg")
    session = jus.scraper("tjmg").session
    request_fn = request_fn_da_sessao(session)
    tjmg_download.validar_captcha(request_fn, session)
    for nome, numero in NUMEROS.items():
        params = {
            "numeroRegistro": "1", "totalLinhas": "1", "linhasPorPagina": "50",
            "numeroUnico": numero, "pesquisaNumeroCNJ": "Pesquisar",
        }
        time.sleep(2)
        conteudo = request_fn("GET", NUMERO_URL, params=params).content
        conteudo = _INTEIRO_TEOR_DO_ESPELHO.sub(rb"\1\2", _OPCOES.sub(b"", conteudo))
        dump(dest / f"numero_{nome}.html", conteudo)
        logger.info("[tjmg/numero] %s -> numero_%s.html", numero, nome)


def _pedir_pdf(id_acordao: str) -> bytes:
    """A resposta da rota do PDF, fora da sessão da busca: ela não pede o captcha."""
    resposta = requests.get(
        INTEIRO_TEOR_URL,
        params=parametros_do_pdf(id_acordao),
        headers={"User-Agent": jus.scraper("tjmg").USER_AGENT},
        timeout=60,
    )
    resposta.raise_for_status()
    return resposta.content


def _capture_searches(scraper, state: dict, counters: dict[str, int]) -> None:
    """The typical, single-page, empty, database-error, too-many and categorized searches."""
    # Typical: 2-page pagination, with date filter to avoid the
    # "muitos resultados" cap (see ``muitos_resultados`` below).
    state["scenario"] = "typical"
    counters.clear()
    # A busca só pede o formulário quando há filtro por nome; o gancho o grava daqui.
    scraper.session.get(tjmg_download.FORM_URL, timeout=60).raise_for_status()
    df = scraper.cjsg(
        "dano moral",
        paginas=range(1, 3),
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
        data_julgamento_inicio="01/01/2025",
        data_julgamento_fim="31/01/2025",
    )
    logger.info("[tjmg/typical] DataFrame columns: %s", list(df.columns))
    logger.info("[tjmg/typical] rows: %s", len(df))

    # Single page: a narrower phrase whose hits fit in one page.
    state["scenario"] = "single_page"
    counters.clear()
    df = scraper.cjsg(
        "homicidio qualificado dolo eventual",
        paginas=1,
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
        data_julgamento_inicio="01/01/2025",
        data_julgamento_fim="31/01/2025",
    )
    logger.info("[tjmg/single_page] rows: %s", len(df))

    # Zero hits.
    state["scenario"] = "no_results"
    counters.clear()
    df = scraper.cjsg(
        "juscraper_probe_zero_hits_xyzqwe",
        paginas=1,
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
        data_julgamento_inicio="01/01/2025",
        data_julgamento_fim="31/01/2025",
    )
    logger.info("[tjmg/no_results] rows: %s (expected 0)", len(df))

    # The database error: only the download, which raises on it.
    state["scenario"] = "erro_ora"
    try:
        scraper.cjsg_download("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    except TJMGBuscaSemListaError as exc:
        logger.info("[tjmg/erro_ora] %s", exc)
    except ValueError as exc:
        logger.warning("[tjmg/erro_ora] no ORA-20000 this time (%s); erro_ora.html kept", exc)
    else:
        logger.warning("[tjmg/erro_ora] the portal listed the hits; erro_ora.html kept")
    # A common search with too many hits: the download raises ValueError.
    state["scenario"] = "muitos_resultados"
    try:
        scraper.cjsg_download(
            "dano moral",
            paginas=1,
            tamanho_pagina=TAMANHO_DOS_SAMPLES,
            data_julgamento_inicio="01/01/2025",
            data_julgamento_fim="31/03/2025",
        )
    except ValueError as exc:
        logger.info("[tjmg/muitos_resultados] %s", exc)
    else:
        raise SystemExit("[tjmg/muitos_resultados] the portal listed the hits; pick a broader search")
    # The categorized search, followed into each category's list.
    state["scenario"] = "categorizada"
    counters.clear()
    scraper.cjsg_download(
        "usucapiao",
        paginas=range(1, 3),
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
        data_julgamento_inicio="01/01/2025",
        data_julgamento_fim="31/12/2025",
    )


def _capture_teto(scraper, state: dict) -> None:
    """Page 1 of a search just below the cap of the common search, and of one just above it."""
    state["scenario"] = "teto_listada"
    raw = scraper.cjsg_download(
        "dano moral",
        paginas=1,
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
        data_julgamento_inicio="04/02/2025",
        data_julgamento_fim="27/02/2025",
    )
    logger.info("[tjmg/teto_listada] pages: %s", len(raw))
    state["scenario"] = "teto_recusada"
    try:
        scraper.cjsg_download(
            "dano moral",
            paginas=1,
            tamanho_pagina=TAMANHO_DOS_SAMPLES,
            data_julgamento_inicio="03/02/2025",
            data_julgamento_fim="27/02/2025",
        )
    except ValueError as exc:
        logger.info("[tjmg/teto_recusada] %s", exc)
    else:
        raise SystemExit("[tjmg/teto_recusada] the portal listed the hits; the cap moved")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] == ["sem_palavras"]:
        capture_sem_palavras()
    elif sys.argv[1:] == ["inteiro_teor"]:
        capture_inteiro_teor()
    elif sys.argv[1:] == ["numero"]:
        capture_numero()
    else:
        main()
