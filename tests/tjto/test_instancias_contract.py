"""As instâncias do ``cjsg`` do TJTO e o que o ``cjpg`` deixa de fora (#1456, #1457).

O portal guarda as turmas recursais junto do 1º grau e as marca só pela
competência. Os acórdãos das duas instâncias saem numa busca; as monocráticas,
uma busca por instância.
"""
from __future__ import annotations

import re

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjto.download import BASE_URL
from juscraper.courts.tjto.schemas import InputCJPGTJTO
from tests._helpers import corpo_form_enviado, load_sample, relogio_do_intervalo

_TURMAS = "fq_competencia[TURMAS RECURSAIS]"
_INSTANCIA = "tip_criterio_inst"


def _portal(*, turmas_no_ar: bool = True) -> None:
    """O portal que responde pelo tipo e pela instância do corpo; sem ``turmas_no_ar``, a busca delas dá HTTP 503."""

    def responder(pedido):
        corpo = corpo_form_enviado(pedido)
        if _TURMAS in corpo and not turmas_no_ar:
            return 503, {}, ""
        if corpo["type_minuta_selected"] == "1":
            amostra = "single_page" if corpo[_INSTANCIA] == "2" else "duas_instancias"
        else:
            amostra = "decisoes_turmas_recursais" if _TURMAS in corpo else "decisoes_single_page"
        return 200, {}, load_sample("tjto", f"cjsg/{amostra}.html")

    responses.add_callback(
        responses.POST, BASE_URL, callback=responder, content_type="text/html; charset=utf-8"
    )


def _buscas() -> list[tuple[str, bool]]:
    """De cada pedido, o ``tip_criterio_inst`` e se foi só às turmas."""
    corpos = [corpo_form_enviado(chamada.request) for chamada in responses.calls]
    return [(corpo[_INSTANCIA], _TURMAS in corpo) for corpo in corpos]


@responses.activate
def test_acordaos_das_duas_instancias_vem_numa_busca_so():
    _portal()

    df = jus.scraper("tjto").cjsg("cancelamento de voo", paginas=1)

    assert _buscas() == [("", False)]
    assert df["instancia"].value_counts().to_dict() == {"turma_recursal": 11, "segundo_grau": 9}
    assert set(df.loc[df["instancia"] == "turma_recursal", "competencia"]) == {"TURMAS RECURSAIS"}


@pytest.mark.parametrize("tipo_documento", ["acordaos", "decisoes"])
@pytest.mark.parametrize(
    ("filtros", "busca"),
    [({"turmas_recursais": False}, ("2", False)), ({"segundo_grau": False}, ("", True))],
)
@responses.activate
def test_uma_instancia_custa_uma_busca(filtros, busca, tipo_documento):
    _portal()

    jus.scraper("tjto").cjsg("cancelamento de voo", paginas=1, tipo_documento=tipo_documento, **filtros)

    assert _buscas() == [busca]


@responses.activate
def test_monocraticas_custam_uma_busca_por_instancia(mocker):
    pausas = relogio_do_intervalo(mocker)
    _portal()

    df = jus.scraper("tjto").cjsg("cancelamento de voo", paginas=1, tipo_documento="decisoes")

    assert _buscas() == [("2", False), ("", True)]
    assert df["instancia"].drop_duplicates().tolist() == ["segundo_grau", "turma_recursal"]
    assert (df["instancia"] == "turma_recursal").sum() == 5
    assert pausas == [1]


@responses.activate
def test_sentencas_buscam_so_as_turmas_porque_o_tribunal_nao_as_tem():
    _portal()

    jus.scraper("tjto").cjsg_download("cancelamento de voo", paginas=1, tipo_documento="sentencas")

    assert _buscas() == [("", True)]


@responses.activate
def test_falha_nas_turmas_guarda_o_tribunal_e_a_pasta_continua_dali(mocker, tmp_path):
    mocker.patch("time.sleep")
    _portal(turmas_no_ar=False)
    pedido = {"pesquisa": "voo", "paginas": 1, "tipo_documento": "decisoes", "retomada": tmp_path}

    with pytest.raises(ColetaParcialError, match="parou na busca turma_recursal"):
        jus.scraper("tjto").cjsg(**pedido)
    responses.reset()
    _portal()
    df = jus.scraper("tjto").cjsg(**pedido)

    assert _buscas() == [("", True)]
    assert set(df["instancia"]) == {"segundo_grau", "turma_recursal"}


def test_as_duas_instancias_desligadas_levantam():
    with pytest.raises(ValidationError, match="segundo_grau"):
        jus.scraper("tjto").cjsg("voo", segundo_grau=False, turmas_recursais=False)


def test_cjpg_recusa_acordaos_e_diz_onde_estao():
    with pytest.raises(ValidationError, match=re.escape("cjsg(segundo_grau=False)")):
        InputCJPGTJTO.model_validate({"pesquisa": "voo", "tipo_documento": "acordaos"})


@responses.activate
def test_cjpg_tira_as_linhas_das_turmas_recursais():
    """A página de 1º grau com uma decisão marcada como de turma recursal perde só essa linha."""
    pagina = load_sample("tjto", "cjpg/sentencas_page_01.html")
    com_turma, trocas = re.subn(r"(Competência\s*</td>\s*<td[^>]*>)[^<]*", r"\1TURMAS RECURSAIS", pagina, count=1)
    assert trocas == 1
    responses.add(responses.POST, BASE_URL, body=com_turma)

    df = jus.scraper("tjto").cjpg("despejo", paginas=1)

    todas = jus.scraper("tjto").cjpg_parse([pagina])
    pd.testing.assert_frame_equal(df, todas.iloc[1:].reset_index(drop=True))
    assert "instancia" not in df
