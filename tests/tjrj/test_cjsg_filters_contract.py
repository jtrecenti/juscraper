"""Filter-propagation contract for TJRJ cjsg.

The TJRJ ASPX backend exposes only year-level granularity (``cmbAnoInicio``
/ ``cmbAnoFim``); ``data_julgamento_*`` and ``data_publicacao_*`` are
**not** accepted — :class:`InputCJSGTJRJ` rejects them via
``extra="forbid"`` (refs #93, #143). Code that previously relied on the
silent ``warn_unsupported`` behaviour now receives a :class:`TypeError`.
"""
import json
from typing import Any

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjrj.download import FORM_URL, RESULT_URL, build_cjsg_payload, extract_viewstate_fields
from tests._helpers import assert_unknown_kwarg_raises, corpo_form_enviado, load_sample, urlencoded_body_subset_matcher

RESULTS_PAGE_URL = "https://www3.tjrj.jus.br/EJURIS/ProcessarConsJurisES.aspx"


def _form_html() -> str:
    return load_sample("tjrj", "cjsg/post_initial.html")


def _xhr_no_results() -> dict:
    payload: dict = json.loads(load_sample("tjrj", "cjsg/xhr_no_results.json"))
    return payload


def _expected_body_subset(pesquisa: str, **overrides) -> dict:
    hidden = extract_viewstate_fields(_form_html())
    body: dict = build_cjsg_payload(hidden=hidden, pesquisa=pesquisa, **overrides)
    body.pop("__VIEWSTATE", None)
    body.pop("__VIEWSTATEGENERATOR", None)
    body.pop("__EVENTVALIDATION", None)
    return body


def _add_form_get() -> None:
    responses.add(responses.GET, FORM_URL, body=_form_html(), status=200,
                  content_type="text/html; charset=utf-8")


def _add_form_post(pesquisa: str, page_seq: int = 0, **overrides) -> None:
    """Form POST answered like the backend: 302 to the results page with ``PageSeq``."""
    responses.add(
        responses.POST, FORM_URL, status=302,
        headers={"Location": f"/EJURIS/ProcessarConsJurisES.aspx?PageSeq={page_seq}&Version=1.2.2.3"},
        match=[urlencoded_body_subset_matcher(_expected_body_subset(pesquisa, **overrides))],
    )
    responses.add(responses.GET, RESULTS_PAGE_URL, body=b"", status=200)


def _add_xhr_zero() -> None:
    responses.add(
        responses.POST, RESULT_URL,
        json=_xhr_no_results(), status=200,
        match=[json_params_matcher({"numPagina": 0, "pageSeq": "0"})],
    )


@responses.activate
def test_cjsg_all_filters_land_in_form_body(mocker):
    """Every TJRJ public filter must reach the ASPX form body."""
    mocker.patch("time.sleep")
    _add_form_get()
    _add_form_post(
        "dano moral",
        ano_inicio="2023", ano_fim="2024",
        competencia="2", origem="1",
        tipo_acordao=False, tipo_monocratica=True,
        magistrado_codigo="123,456",
        orgao_codigo="789",
    )
    _add_xhr_zero()

    df = jus.scraper("tjrj").cjsg(
        "dano moral",
        paginas=1,
        ano_inicio=2023, ano_fim=2024,
        competencia="2", origem="1",
        tipo_acordao=False, tipo_monocratica=True,
        magistrado_codigo="123,456",
        orgao_codigo="789",
    )

    assert isinstance(df, pd.DataFrame)
    # Com chkEmentario marcado, o servidor ignorava o chkAcordao desmarcado.
    busca = corpo_form_enviado(responses.calls[1].request)
    assert "ctl00$ContentPlaceHolder1$chkAcordao" not in busca
    assert "ctl00$ContentPlaceHolder1$chkEmentario" not in busca


def test_cjsg_data_julgamento_raises_typeerror():
    """``data_julgamento_*`` not accepted — TJRJ has only year granularity."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjrj").cjsg, "data_julgamento_inicio", "dano moral", paginas=1,
    )


def test_cjsg_data_publicacao_raises_typeerror():
    """``data_publicacao_*`` is also rejected — TJRJ does not expose it."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjrj").cjsg, "data_publicacao_inicio", "dano moral", paginas=1,
    )


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJRJ` raise ``TypeError`` with
    the field name, instead of being silently dropped (refs #93, #143)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjrj").cjsg, "kwarg_inventado", "dano moral", paginas=1,
    )


def test_cjsg_download_unknown_kwarg_raises():
    """``cjsg_download`` rejects unknown kwargs at the lower-level entry point
    too — guards against silent drop when the caller skips :meth:`cjsg`."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjrj").cjsg_download, "kwarg_inventado", "dano moral", paginas=1,
    )


#: Aliases deprecados que saíram na 0.6.0: os de ``pesquisa`` e os de datas.
_ALIASES_REMOVIDOS = (
    "query", "termo", "data_inicio", "data_fim",
    "data_julgamento_de", "data_julgamento_ate", "data_publicacao_de", "data_publicacao_ate",
)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize("nome_antigo", _ALIASES_REMOVIDOS)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """O alias que saiu na 0.6.0 chega ao schema e levanta ``TypeError``, em vez de ser ignorado."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjrj"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJRJScraper.{metodo}()",
    )


def test_cjsg_download_recusa_tipo_acordao_por_posicao():
    """``tipo_acordao`` é só nomeado desde a 0.6.0: por posição, ``TypeError`` nativo, sem aviso."""
    scraper: Any = jus.scraper("tjrj")  # o mypy recusaria a chamada errada de propósito
    with pytest.raises(TypeError, match="positional argument"):
        scraper.cjsg_download(
            "dano moral", 1, 2024, 2024, None, "1", True,  # noqa: FBT003 - booleano por posição é o caso testado
        )
