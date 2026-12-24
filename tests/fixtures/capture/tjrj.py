"""Capture cjsg samples for TJRJ.

Run from repo root::

    python -m tests.fixtures.capture.tjrj                 # tudo
    python -m tests.fixtures.capture.tjrj inteiro_teor    # só o inteiro teor

Saves the live form HTML (with fresh ``__VIEWSTATE``) and the JSON XHR
payloads under ``tests/tjrj/samples/cjsg/``. The TJRJ flow has three
steps: (1) ``GET`` the form to extract hidden fields, (2) ``POST`` the
form to seed the server-side session, (3) ``POST`` the JSON XHR per page.
The contract test mocks all three. When ``origem`` differs from the form
default, step (2) is preceded by the ``cmbOrigem`` postback, whose HTML is
also saved.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from urllib.parse import parse_qs, urlparse

import requests

from juscraper.core.download import tem_cabecalho_pdf
from juscraper.courts.tjrj.acordao import INTEIRO_TEOR_URL
from juscraper.courts.tjrj.client import TJRJScraper
from juscraper.courts.tjrj.download import (
    _FORMULARIO,
    FORM_URL,
    RESULT_URL,
    build_cjsg_payload,
    extract_default_year,
    extract_viewstate_fields,
)
from juscraper.courts.tjrj.schemas import InputCJSGTJRJ
from juscraper.utils.pagination import exigir_pagina

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

USER_AGENT = TJRJScraper.USER_AGENT


def _form_and_postback(
    session: requests.Session, pesquisa: str, ano: str, origem: str,
) -> tuple[requests.Response, dict, requests.Response | None]:
    """GET the form and, for an ``origem`` other than ``"1"``, run the ``cmbOrigem`` postback.

    Returns the GET response, the search body (hidden fields already updated
    by the postback) and the postback response, if any. An empty ``ano``
    takes the form default (the newest year).
    """
    get_resp = session.get(FORM_URL, timeout=30)
    get_resp.raise_for_status()
    default_year = extract_default_year(exigir_pagina(get_resp.text, _FORMULARIO, url=FORM_URL))
    body = build_cjsg_payload(
        extract_viewstate_fields(get_resp.text), InputCJSGTJRJ.model_validate({"pesquisa": pesquisa, "origem": origem}),
        ano_inicio=ano or default_year, ano_fim=ano or default_year,
    )
    postback_resp = None
    if origem != "1":
        postback = dict(body, __EVENTTARGET="ctl00$ContentPlaceHolder1$cmbOrigem")
        postback_resp = session.post(FORM_URL, data=postback, timeout=30)
        postback_resp.raise_for_status()
        body.update(extract_viewstate_fields(postback_resp.text))
    return get_resp, body, postback_resp


def _seed_session(
    session: requests.Session, pesquisa: str, ano: str, origem: str = "1",
) -> tuple[bytes, bytes | None, str]:
    """Run GET + POST and return the GET HTML, the origin postback HTML and the PageSeq.

    ``ano`` is required: in 2026-04-30 the TJRJ backend started returning
    a 500 on ``cmbAnoInicio``/``cmbAnoFim`` empty (refs #143). Captures
    always pin a year so they match the contract test fixtures.
    """
    get_resp, body, postback_resp = _form_and_postback(session, pesquisa, ano, origem)
    post_resp = session.post(FORM_URL, data=body, timeout=30, allow_redirects=True)
    post_resp.raise_for_status()
    page_seq = parse_qs(urlparse(post_resp.url).query)["PageSeq"][0]
    logger.info("[tjrj] form redirect: %s", post_resp.history[0].headers.get('Location'))
    postback_html = postback_resp.content if postback_resp is not None else None
    return get_resp.content, postback_html, page_seq


def _fetch_xhr(session: requests.Session, num_pagina_0: int, page_seq: str) -> dict:
    payload = {"numPagina": num_pagina_0, "pageSeq": page_seq}
    resp = session.post(
        RESULT_URL,
        json=payload,
        headers={
            "Content-Type": "application/json; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
        },
        timeout=60,
    )
    resp.raise_for_status()
    response_payload: dict = resp.json()
    return response_payload


def _capture_query(  # noqa: PLR0913 - sessão, consulta e as opções de cada captura
    session: requests.Session,
    dest,
    pesquisa: str,
    *,
    ano: str,
    save_form: bool,
    page_files: dict[int, str],
    origem: str = "1",
    postback_file: str | None = None,
) -> None:
    form_html, postback_html, page_seq = _seed_session(session, pesquisa, ano, origem)
    if save_form:
        dump(dest / "post_initial.html", form_html)
        logger.info("[tjrj] form HTML for '%s' saved (bytes=%s)", pesquisa, len(form_html))
    if postback_file and postback_html is not None:
        dump(dest / postback_file, postback_html)
        logger.info("[tjrj] origem=%s postback HTML saved (bytes=%s)", origem, len(postback_html))
    for num_pagina_0, filename in page_files.items():
        payload = _fetch_xhr(session, num_pagina_0, page_seq)
        dump(dest / filename, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        total = payload.get("d", {}).get("TotalDocs")
        logger.info("[tjrj] '%s' page=%s -> %s (TotalDocs=%s)", pesquisa, num_pagina_0, filename, total)


def _capture_postback(session: requests.Session, dest, origem: str, filename: str) -> None:
    """Save only the ``cmbOrigem`` postback HTML, with the combos of that ``origem``.

    The search itself is not run: the contract tests use these forms to check
    the years and competencias sent for each origin.
    """
    _, _, postback_resp = _form_and_postback(session, "dano", "", origem)
    assert postback_resp is not None
    dump(dest / filename, postback_resp.content)
    logger.info("[tjrj] origem=%s postback HTML saved (bytes=%s)", origem, len(postback_resp.content))


# Inteiro teor pelo ``ArqGed``: arquivo em ``inteiro_teor/`` e a chave.
CENARIOS_INTEIRO_TEOR: list[tuple[str, str]] = [
    # O acórdão (CodDoc 5371347) de ``cjsg/xhr_page_01.json``.
    ("acordao.pdf", "0004CE35C2DDCD1C61C6476F3D33D9B16F9BC5175D1C4536"),
    # A chave do acórdão com o último dígito trocado: "20002 - Documento inexistente".
    ("documento_inexistente.html", "0004CE35C2DDCD1C61C6476F3D33D9B16F9BC5175D1C4537"),
    # Chave zerada: o mesmo "Erro na obtenção do documento", com outra mensagem.
    ("erro_na_obtencao.html", "0" * 48),
]


def _capture_inteiro_teor() -> None:
    """Save the ``gedcacheweb`` answers; ``dump`` troca o PDF, que cita as partes, por um fictício."""
    for arquivo, arq_ged in CENARIOS_INTEIRO_TEOR:
        time.sleep(1)
        resposta = requests.get(
            INTEIRO_TEOR_URL, params={"UZIP": "1", "GEDID": arq_ged}, headers={"User-Agent": USER_AGENT}, timeout=60
        )
        resposta.raise_for_status()
        if tem_cabecalho_pdf(resposta.content) != arquivo.endswith(".pdf"):
            raise RuntimeError(f"inteiro_teor/{arquivo}: a resposta mudou ({resposta.content[:60]!r})")
        dump(samples_dir_for("tjrj", "inteiro_teor") / arquivo, resposta.content)
        logger.info("[tjrj] inteiro_teor/%s saved (bytes=%s)", arquivo, len(resposta.content))


def main() -> None:
    """Capture cjsg and inteiro teor samples for TJRJ."""
    _capture_inteiro_teor()
    if sys.argv[1:] == ["inteiro_teor"]:
        return
    dest = samples_dir_for("tjrj", "cjsg")

    typical_session = requests.Session()
    typical_session.headers.update({"User-Agent": USER_AGENT})
    _capture_query(
        typical_session,
        dest,
        "dano moral",
        ano="2024",
        save_form=True,
        page_files={0: "xhr_page_01.json", 1: "xhr_page_02.json"},
    )

    single_session = requests.Session()
    single_session.headers.update({"User-Agent": USER_AGENT})
    _capture_query(
        single_session,
        dest,
        "usucapiao extraordinario predio rural familia",
        ano="2024",
        save_form=False,
        page_files={0: "xhr_single_page.json"},
    )

    none_session = requests.Session()
    none_session.headers.update({"User-Agent": USER_AGENT})
    _capture_query(
        none_session,
        dest,
        "juscraper_probe_zero_hits_xyzqwe",
        ano="2024",
        save_form=False,
        page_files={0: "xhr_no_results.json"},
    )

    # Turma Recursal (origem="4"): the form needs the cmbOrigem postback.
    turma_recursal_session = requests.Session()
    turma_recursal_session.headers.update({"User-Agent": USER_AGENT})
    _capture_query(
        turma_recursal_session,
        dest,
        "cancelamento de voo",
        ano="2025",
        save_form=False,
        page_files={0: "xhr_turma_recursal.json"},
        origem="4",
        postback_file="postback_origem_turma_recursal.html",
    )

    # Tribunais de Alcada (anos 1975-1998; o Criminal so com a competencia 2)
    # e Conselho da Magistratura (sem competencia): so o form de cada origem.
    for origem, filename in (
        ("2", "postback_origem_alcada_civel.html"),
        ("3", "postback_origem_alcada_criminal.html"),
        ("5", "postback_origem_conselho_magistratura.html"),
    ):
        postback_session = requests.Session()
        postback_session.headers.update({"User-Agent": USER_AGENT})
        _capture_postback(postback_session, dest, origem, filename)

    logger.info("[tjrj] ALL samples written to %s", dest)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
