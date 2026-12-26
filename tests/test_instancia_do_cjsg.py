"""A coluna ``instancia`` em todo ``cjsg`` de tribunal com turma recursal (#1457).

O CHANGELOG e ``docs/api-conventions.md`` mandam quem usa ``jus.cjsg``, que não recebe ``segundo_grau`` nem
``turmas_recursais``, filtrar por ela. O tribunal sem a coluna, ou com outro valor nela, sumiria do filtro sem aviso.
"""
from __future__ import annotations

from typing import get_args

import pandas as pd
import pytest

from juscraper.schemas.cjsg import Instancia
from tests.schemas._output_columns import resultado_lido, resultados_lidos, tabelas_do_resultado
from tests.schemas._registro import OUTPUT_SCHEMAS, resolve

#: Raspadores com ``cjsg`` e sem a coluna, com o motivo.
SEM_A_COLUNA: dict[str, str] = {
    "stm": "a Justiça Militar da União não tem juizados especiais nem turma recursal",
    "tse": "a Justiça Eleitoral não tem juizados especiais nem turma recursal; a coluna `tribunal` separa os TREs",
}
#: Tribunais em que a coluna existe e sai vazia em toda linha, com o motivo.
SEMPRE_VAZIA: dict[str, str] = {
    "tjpb": "a resposta da busca não traz o órgão, e a origem do portal quase não marca as turmas recursais",
}

SIGLAS = sorted(sigla for sigla, endpoint in OUTPUT_SCHEMAS if endpoint == "cjsg")
COM_A_COLUNA = [sigla for sigla in SIGLAS if sigla not in SEM_A_COLUNA]


def _valores_nos_samples(sigla: str) -> set[object]:
    """Os valores da coluna em todas as linhas que o parser lê dos samples; ``KeyError`` na tabela sem ela."""
    return {
        valor
        for resultado in resultados_lidos(sigla, "cjsg").values()
        for tabela in tabelas_do_resultado(resultado).values()
        for valor in tabela["instancia"].dropna()
    }


@pytest.mark.parametrize("sigla", SIGLAS)
def test_o_schema_declara_a_coluna(sigla):
    campo = resolve(*OUTPUT_SCHEMAS[sigla, "cjsg"]).model_fields.get("instancia")

    if sigla in SEM_A_COLUNA:
        assert campo is None, f"tire {sigla} de SEM_A_COLUNA"
    else:
        assert campo is not None, f"{sigla}: o Output do cjsg não declara instancia"
        assert get_args(campo.annotation) == (Instancia, type(None))


@pytest.mark.parametrize("sigla", COM_A_COLUNA)
def test_toda_tabela_traz_a_coluna_com_os_valores_comuns(sigla):
    valores = _valores_nos_samples(sigla)

    assert valores <= set(get_args(Instancia))
    assert bool(valores) != (sigla in SEMPRE_VAZIA)


def test_as_excecoes_sao_de_raspadores_com_cjsg():
    assert {*SEM_A_COLUNA, *SEMPRE_VAZIA} <= set(SIGLAS)


SEGUNDO_GRAU, TURMA_RECURSAL = get_args(Instancia)


@pytest.mark.parametrize(
    ("sigla", "arquivo", "coluna", "esperado"),
    [
        pytest.param(
            "tjdft", "results_normal_page_01.json", "orgao_julgador",
            {"SEGUNDA TURMA RECURSAL": TURMA_RECURSAL, "7ª TURMA CÍVEL": SEGUNDO_GRAU}, id="tjdft",
        ),
        pytest.param(
            # A API marca estas com ``turmaRecursal`` falso.
            "tjdft", "turmas_recursais_reunidas.json", "orgao_julgador",
            {"TURMAS RECURSAIS REUNIDAS": TURMA_RECURSAL}, id="tjdft-reunidas",
        ),
        pytest.param(
            # Monocráticas, que vêm sem ``turmaRecursal``.
            "tjdft", "com_decisoes_monocraticas.json", "orgao_julgador", {"1ª Câmara Cível": SEGUNDO_GRAU},
            id="tjdft-monocraticas",
        ),
        pytest.param(
            "tjpe", "results_normal_page_01.json", "orgao_julgador",
            {
                "1º Gabinete da 1ª Turma Recursal do I Colégio Recursal da Capital": TURMA_RECURSAL,
                "3º Gabinete da 2ª Turma Extraordinária": TURMA_RECURSAL,
                "1ª Câmara Regional de Caruaru - 2ª Turma": SEGUNDO_GRAU,
                "Vice-Presidência": SEGUNDO_GRAU,
            },
            id="tjpe",
        ),
        pytest.param(
            "tjpe", "monocraticas.json", "orgao_julgador",
            {
                "3º Gabinete da Primeira Turma Recursal Juizados - JECRC - Garanhuns": TURMA_RECURSAL,
                "1ª Câmara Cível - 1º Gabinete": SEGUNDO_GRAU,
            },
            id="tjpe-monocraticas",
        ),
        pytest.param(
            "tjpi", "results_normal_page_01.html", "orgao_julgador",
            {"2ª Turma Recursal": TURMA_RECURSAL, "2ª Câmara Especializada Cível": SEGUNDO_GRAU}, id="tjpi",
        ),
        pytest.param(
            "tjpr", "results_normal_page_01.html", "orgao_julgador",
            {
                "6ª Turma Recursal dos Juizados Especiais": TURMA_RECURSAL,
                "Turma de Uniformização de Jurisprudência": TURMA_RECURSAL,
                "20ª Câmara Cível": SEGUNDO_GRAU,
            },
            id="tjpr",
        ),
        pytest.param(
            "tjpr", "extinto_tribunal_de_alcada.html", "orgao_julgador",
            {"Sexta Câmara Cível (extinto TA)": None, "8ª Câmara Cível": SEGUNDO_GRAU}, id="tjpr-alcada",
        ),
        pytest.param(
            "tjro", "results_normal_page_01.json", "orgao_julgador_colegiado",
            {"1ª Turma Recursal": TURMA_RECURSAL, "1ª Câmara Especial": SEGUNDO_GRAU}, id="tjro",
        ),
        pytest.param(
            "tjro", "sentencas.json", "orgao_julgador",
            {"Porto Velho - 4º Juizado Especial Cível": None, "Guajará-Mirim - 2ª Vara Cível": None},
            id="tjro-1o-grau",
        ),
        pytest.param("tjrr", "turma_recursal.html", "orgao_julgador", {"Turma Recursal": TURMA_RECURSAL}, id="tjrr"),
        pytest.param(
            "tjrr", "single_page.html", "orgao_julgador",
            {"Câmara Cível": SEGUNDO_GRAU, "Tribunal Pleno": SEGUNDO_GRAU}, id="tjrr-2o-grau",
        ),
        pytest.param(
            "tjrs", "turmas_recursais.json", "nome_tribunal", {"Turmas Recursais": TURMA_RECURSAL}, id="tjrs",
        ),
        pytest.param(
            "tjrs", "tribunal_de_alcada.json", "nome_tribunal",
            {"Tribunal de Justiça do RS": SEGUNDO_GRAU, "Tribunal de Alçada do RS": None}, id="tjrs-alcada",
        ),
    ],
)
def test_cada_origem_sai_com_a_instancia_dela(sigla, arquivo, coluna, esperado):
    (tabela,) = tabelas_do_resultado(resultado_lido(sigla, "cjsg", arquivo)).values()
    linhas = tabela[tabela[coluna].isin(esperado)]
    lido = {origem: {None if pd.isna(v) else v for v in grupo} for origem, grupo in linhas.groupby(coluna)["instancia"]}

    assert lido == {origem: {instancia} for origem, instancia in esperado.items()}
