"""Filter-propagation contract for TJRJ cjsg.

The TJRJ ASPX backend exposes only year-level granularity (``cmbAnoInicio``
/ ``cmbAnoFim``); ``data_julgamento_*`` and ``data_publicacao_*`` are
**not** accepted — :class:`InputCJSGTJRJ` rejects them via
``extra="forbid"`` (refs #93, #143). Code that previously relied on the
silent ``warn_unsupported`` behaviour now receives a :class:`TypeError`.
"""
import warnings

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


def _buscar_com_codigo(mocker, amostra: str, retomada=None, **filtro: str) -> list[str]:
    """Os avisos da busca na 2ª instância, nas duas competências, cada uma com a página ``amostra``."""
    mocker.patch("time.sleep")
    add_form_get()
    for page_seq, competencia in enumerate(("1", "2")):
        add_form_post(
            "dano moral", page_seq, ano_inicio="2024", ano_fim="2024", competencia=competencia,
            **filtro,
        )
        add_xhr(0, amostra, page_seq)
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.scraper("tjrj").cjsg(
            "dano moral", paginas=1, ano_inicio=2024, ano_fim=2024, turmas_recursais=False, retomada=retomada, **filtro
        )
    return [str(aviso.message) for aviso in avisos if "não trouxe decisão" in str(aviso.message)]


@responses.activate
@pytest.mark.parametrize(
    ("filtro", "codigos", "citado"),
    [
        ("orgao_codigo", "431;999999", "orgao_codigo 999999 não está no combo cmbOrgaoJulgador"),
        ("magistrado_codigo", "999999", "magistrado_codigo 999999 não está no combo cmbMagistrado"),
    ],
)
def test_busca_vazia_com_codigo_desconhecido_avisa(mocker, tmp_path, filtro, codigos, citado):
    """O portal devolve zero, sem erro, para o código que não existe (26/12/2026)."""
    (aviso,) = _buscar_com_codigo(mocker, "xhr_no_results.json", tmp_path / "coleta", **{filtro: codigos})

    assert citado in aviso
    assert ("criminal" in aviso) == (filtro == "orgao_codigo")
    pedidos = len(responses.calls)
    # A pasta completa não abre o formulário: volta sem pedido e sem o aviso.
    assert not _buscar_com_codigo(mocker, "xhr_no_results.json", tmp_path / "coleta", **{filtro: codigos})
    assert len(responses.calls) == pedidos


@responses.activate
@pytest.mark.parametrize(
    ("amostra", "codigo"),
    # 449, a Primeira Câmara Criminal, não está na lista do formulário aberto e tem decisões.
    [("xhr_no_results.json", "431"), ("xhr_single_page.json", "449")],
    ids=["conhecido-sem-decisao", "fora-da-lista-com-decisao"],
)
def test_codigo_conhecido_ou_com_decisao_nao_avisa(mocker, amostra, codigo):
    assert not _buscar_com_codigo(mocker, amostra, orgao_codigo=codigo)
