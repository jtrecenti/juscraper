"""Rotas do ``cjsg`` do TJRJ registradas no ``responses`` por mais de um arquivo de teste."""
import contextlib
import json
from collections.abc import Generator
from unittest import mock

import responses
from responses.matchers import json_params_matcher

from juscraper.courts.tjrj import client, download
from juscraper.courts.tjrj.download import FORM_URL, RESULT_URL, build_cjsg_payload, extract_viewstate_fields
from juscraper.courts.tjrj.schemas import InputCJSGTJRJ
from tests._helpers import load_sample, urlencoded_body_subset_matcher

_P = "ctl00$ContentPlaceHolder1$"
_ANOS = {"cmbAnoInicio": "ano_inicio", "cmbAnoFim": "ano_fim"}
RESULTS_PAGE_URL = "https://www3.tjrj.jus.br/EJURIS/ProcessarConsJurisES.aspx"


def form_html() -> str:
    return load_sample("tjrj", "cjsg/post_initial.html")


@contextlib.contextmanager
def sem_formulario() -> Generator[mock.MagicMock, None, None]:
    """O formulário do sample, sem rede, e cada busca registrada com o ``PageSeq`` "<competência>:<início>-<fim>"."""
    with (
        mock.patch.object(client, "abrir_formulario", return_value=form_html()),
        mock.patch.object(
            download, "_formulario_da_origem",
            side_effect=lambda _pedir, _inp, origem, _html: download._Formulario(  # noqa: SLF001 - fora do laço
                origem, form_html(), {}
            ),
        ) as abrir,
        mock.patch.object(
            download, "_registrar_busca",
            side_effect=lambda _pedir, _formulario, competencia, anos: f"{competencia}:{anos[0]}-{anos[1]}",
        ),
    ):
        yield abrir


def xhr_payload(filename: str) -> dict:
    payload: dict = json.loads(load_sample("tjrj", f"cjsg/{filename}"))
    return payload


def _expected_body_subset(pesquisa: str, **overrides) -> dict:
    """Body keys we care about (drops the three rotating hidden fields).

    Built off ``build_cjsg_payload`` so the contract drifts with the source.
    """
    hidden = extract_viewstate_fields(form_html())
    do_form = {nome: overrides.pop(nome) for nome in ("origem", "competencia") if nome in overrides}
    anos = {f"{_P}{combo}": overrides.pop(nome) for combo, nome in _ANOS.items() if nome in overrides}
    body: dict = build_cjsg_payload(
        hidden, InputCJSGTJRJ(pesquisa=pesquisa, **overrides), **{"origem": "1", **do_form}
    ) | anos
    for campo in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"):
        body.pop(campo, None)
    return body


def add_form_get(html: str | None = None) -> None:
    """GET do formulário com ``html`` (por padrão, o sample real de :func:`form_html`)."""
    body = form_html() if html is None else html
    responses.add(responses.GET, FORM_URL, body=body, status=200, content_type="text/html; charset=utf-8")


def add_form_post(pesquisa: str, page_seq: int = 0, **overrides) -> None:
    """O ``POST`` da busca com o corpo esperado, respondido por :func:`add_redirect_da_busca`."""
    add_redirect_da_busca(_expected_body_subset(pesquisa, **overrides), page_seq)


def add_redirect_da_busca(corpo: dict, page_seq: int = 0) -> None:
    """Form POST with ``corpo`` answered like the backend: 302 to the results page with ``PageSeq``."""
    responses.add(
        responses.POST, FORM_URL, status=302,
        headers={"Location": f"/EJURIS/ProcessarConsJurisES.aspx?PageSeq={page_seq}&Version=1.2.2.3"},
        match=[urlencoded_body_subset_matcher(corpo)],
    )
    responses.add(responses.GET, RESULTS_PAGE_URL, body=b"", status=200)


def add_xhr(num_pagina_0: int, sample_filename: str, page_seq: int = 0) -> None:
    responses.add(
        responses.POST, RESULT_URL,
        json=xhr_payload(sample_filename), status=200,
        match=[json_params_matcher({"numPagina": num_pagina_0, "pageSeq": str(page_seq)})],
    )
