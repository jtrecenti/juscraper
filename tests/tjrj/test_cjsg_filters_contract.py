"""Filter-propagation contract for TJRJ cjsg.

The TJRJ ASPX backend exposes only year-level granularity (``cmbAnoInicio``
/ ``cmbAnoFim``); ``data_julgamento_*`` and ``data_publicacao_*`` are
**not** accepted — :class:`InputCJSGTJRJ` rejects them via
``extra="forbid"`` (refs #93, #143). Code that previously relied on the
silent ``warn_unsupported`` behaviour now receives a :class:`TypeError`.
"""
import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from tests._helpers import corpo_form_enviado
from tests.tjrj._cjsg import add_form_get, add_form_post, add_xhr


@responses.activate
def test_cjsg_all_filters_land_in_form_body(mocker):
    """Every TJRJ public filter must reach the ASPX form body."""
    mocker.patch("time.sleep")
    add_form_get()
    add_form_post(
        "dano moral",
        ano_inicio="2023", ano_fim="2024",
        competencia="2", origem="1",
        tipo_acordao=False, tipo_monocratica=True,
        magistrado_codigo="13772;16602",
        orgao_codigo="12290",
    )
    add_xhr(0, "xhr_no_results.json")

    df = jus.scraper("tjrj").cjsg(
        "dano moral",
        paginas=1,
        ano_inicio=2023, ano_fim=2024,
        competencia="2", origem="1",
        tipo_acordao=False, tipo_monocratica=True,
        magistrado_codigo="13772;16602",
        orgao_codigo="12290",
    )

    assert isinstance(df, pd.DataFrame)
    # Com chkEmentario marcado, o servidor ignorava o chkAcordao desmarcado.
    busca = corpo_form_enviado(responses.calls[1].request)
    assert "ctl00$ContentPlaceHolder1$chkAcordao" not in busca
    assert "ctl00$ContentPlaceHolder1$chkEmentario" not in busca
    # Os campos dos filtros conferidos ao vivo (#1127), com os valores dos testes de integração.
    assert busca["ctl00$ContentPlaceHolder1$chkDecMon"] == "on"
    assert busca["ctl00$ContentPlaceHolder1$cmbCompetencia"] == "2"
    assert busca["ctl00$ContentPlaceHolder1$hfCodOrgs"] == "12290"


@responses.activate
def test_sem_acordaos_e_sem_monocraticas_levanta_antes_da_busca():
    """O portal ignora as duas caixas desmarcadas juntas e devolve os dois tipos (25/12/2026)."""
    with pytest.raises(ValidationError, match="tipo_acordao e tipo_monocratica"):
        jus.scraper("tjrj").cjsg("dano moral", paginas=1, tipo_acordao=False, tipo_monocratica=False)

    assert not responses.calls
