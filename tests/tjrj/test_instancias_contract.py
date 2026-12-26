"""As duas instâncias do ``cjsg`` do TJRJ: uma busca na 2ª instância e outra na Turma Recursal (#1457)."""
from __future__ import annotations

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.courts.tjrj.download import FORM_URL, RESULT_URL
from juscraper.courts.tjrj.schemas import InputCJSGTJRJ
from tests._helpers import (
    corpo_form_enviado,
    gravar_instancia_como_a_0_7_0,
    gravar_meta_da_retomada,
    load_sample,
    meta_da_retomada,
    relogio_do_intervalo,
)
from tests.tjrj._cjsg import RESULTS_PAGE_URL, add_form_get, add_xhr

_ORIGEM = "ctl00$ContentPlaceHolder1$cmbOrigem"


def _portal(*, turma: str | None = "xhr_turma_recursal.json") -> None:
    """O portal com as duas origens: a 2ª instância é a busca 0 da sessão, e a Turma Recursal, a 1.

    Com ``turma=None``, a página da Turma Recursal responde HTTP 503.
    """
    add_form_get()

    def formulario(pedido):
        corpo = corpo_form_enviado(pedido)
        if corpo["__EVENTTARGET"] == _ORIGEM:
            return 200, {}, load_sample("tjrj", "cjsg/postback_origem_turma_recursal.html")
        page_seq = int(corpo[_ORIGEM] == "4")
        return 302, {"Location": f"/EJURIS/ProcessarConsJurisES.aspx?PageSeq={page_seq}&Version=1.2.2.3"}, ""

    responses.add_callback(responses.POST, FORM_URL, callback=formulario)
    responses.add(responses.GET, RESULTS_PAGE_URL, body=b"", status=200)
    add_xhr(0, "xhr_single_page.json", page_seq=0)
    if turma is not None:
        add_xhr(0, turma, page_seq=1)
    else:
        matcher = json_params_matcher({"numPagina": 0, "pageSeq": "1"})
        responses.add(responses.POST, RESULT_URL, status=503, match=[matcher])


def _origens_buscadas() -> list[str]:
    corpos = [corpo_form_enviado(c.request) for c in responses.calls if c.request.url == FORM_URL and c.request.body]
    return [corpo[_ORIGEM] for corpo in corpos if corpo["__EVENTTARGET"] != _ORIGEM]


@responses.activate
def test_padrao_busca_as_duas_origens_com_um_formulario_so(mocker):
    pausas = relogio_do_intervalo(mocker)
    _portal()

    df = jus.scraper("tjrj").cjsg("dano moral", competencia=1, paginas=1)

    assert df["instancia"].tolist() == ["segundo_grau"] * 2 + ["turma_recursal"] * 10
    assert _origens_buscadas() == ["1", "4"]
    assert [c.request.method for c in responses.calls if c.request.url == FORM_URL].count("GET") == 1
    assert pausas == [1]  # entre uma busca e a outra


@pytest.mark.parametrize(
    ("filtros", "origens"),
    [
        ({"turmas_recursais": False}, ["1"]),
        ({"origem": "1"}, ["1"]),
        ({"segundo_grau": False}, ["4"]),
        ({"origem": 4}, ["4"]),
    ],
)
@responses.activate
def test_uma_instancia_custa_uma_busca(mocker, filtros, origens):
    mocker.patch("time.sleep")
    _portal()

    jus.scraper("tjrj").cjsg("dano moral", competencia=1, paginas=1, **filtros)

    assert _origens_buscadas() == origens


@pytest.mark.parametrize("instancia", [{"segundo_grau": True}, {"turmas_recursais": False}])
def test_origem_nao_combina_com_os_parametros_das_instancias(instancia):
    with pytest.raises(ValidationError, match=f"origem escolhe .* não combina com {next(iter(instancia))}"):
        InputCJSGTJRJ(pesquisa="dano moral", origem="2", **instancia)


def test_origem_fora_das_instancias_vai_sozinha():
    inp = InputCJSGTJRJ(pesquisa="dano moral", origem="5")

    assert inp.instancias == ()
    assert list(inp.origens.values()) == ["5"]


@responses.activate
def test_competencia_fazendaria_busca_so_a_turma_recursal_com_aviso(mocker):
    """O formulário da 2ª instância não tem a competência 3, e a busca nela daria erro."""
    mocker.patch("time.sleep")
    _portal()

    with pytest.warns(UserWarning, match="só existe na Turma Recursal"):
        df = jus.scraper("tjrj").cjsg("dano moral", competencia=3, paginas=1)

    assert _origens_buscadas() == ["4"]
    assert set(df["instancia"]) == {"turma_recursal"}


@responses.activate
def test_falha_na_turma_recursal_guarda_a_segunda_instancia(mocker):
    mocker.patch("time.sleep")
    _portal(turma=None)

    with pytest.raises(ColetaParcialError, match="parou na busca turma_recursal") as erro:
        jus.scraper("tjrj").cjsg("dano moral", competencia=1, paginas=1)

    assert erro.value.resultado["instancia"].tolist() == ["segundo_grau"] * 2


@responses.activate
def test_retomada_continua_na_instancia_que_faltou(mocker, tmp_path):
    mocker.patch("time.sleep")
    _portal(turma=None)
    with pytest.raises(ColetaParcialError):
        jus.scraper("tjrj").cjsg("dano moral", competencia=1, paginas=1, retomada=tmp_path)
    responses.reset()
    _portal()

    df = jus.scraper("tjrj").cjsg("dano moral", competencia=1, paginas=1, retomada=tmp_path)

    assert _origens_buscadas() == ["4"]
    assert df["instancia"].tolist() == ["segundo_grau"] * 2 + ["turma_recursal"] * 10
    responses.reset()
    pd.testing.assert_frame_equal(jus.scraper("tjrj").cjsg(
        "dano moral", competencia=1, paginas=1, retomada=tmp_path), df
    )


@pytest.mark.parametrize(("origem", "filtros"), [("1", {"turmas_recursais": False}), ("4", {"segundo_grau": False})])
@responses.activate
def test_pasta_da_0_7_0_continua_com_a_mesma_origem_e_recusa_as_duas(mocker, tmp_path, origem, filtros):
    mocker.patch("time.sleep")
    _portal()
    tjrj = jus.scraper("tjrj")
    antes = tjrj.cjsg("dano moral", competencia=1, paginas=1, retomada=tmp_path, **filtros)
    gravar_instancia_como_a_0_7_0(tmp_path, nome="origem", valor=origem)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="False na pasta, True agora"):
        tjrj.cjsg("dano moral", competencia=1, paginas=1, retomada=tmp_path)
    for mesma_busca in (filtros, {"origem": origem}):
        depois = tjrj.cjsg("dano moral", competencia=1, paginas=1, retomada=tmp_path, **mesma_busca)
        pd.testing.assert_frame_equal(depois, antes)


@responses.activate
def test_pasta_da_0_7_0_do_tribunal_de_alcada_continua(mocker, tmp_path):
    mocker.patch("time.sleep")
    _portal()
    tjrj = jus.scraper("tjrj")
    antes = tjrj.cjsg("dano moral", competencia=1, paginas=1, retomada=tmp_path, origem="2")
    identidade = meta_da_retomada(tmp_path, "identidade")
    assert identidade["busca"].pop("origem") == "2"
    gravar_meta_da_retomada(tmp_path, "identidade", identidade)
    gravar_instancia_como_a_0_7_0(tmp_path, nome="origem", valor="2")
    responses.reset()

    depois = tjrj.cjsg("dano moral", competencia=1, paginas=1, retomada=tmp_path, origem="2")
    pd.testing.assert_frame_equal(depois, antes)
