"""Filtros desconhecidos, removidos ou sem campo no portal devem chegar à validação antes da rede."""
import pytest
import responses

import juscraper as jus
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises

# O TJAC exercita o caminho herdado pelos demais eSAJ puros.
_ALIASES_POR_BUSCA = {
    ("stm", "cjsg"): ["campo"],
    ("tjac", "cjsg"): [],
    ("tjba", "cjsg"): ["items_per_page", "classes"],
    ("tjdft", "cjsg"): ["quantidade_por_pagina", "inteiro_teor"],
    ("tjes", "cjsg"): ["magistrado", "classe_judicial", "per_page"],
    ("tjes", "cjpg"): ["magistrado", "classe_judicial", "per_page", "jurisdicao"],
    ("tjmg", "cjsg"): ["linhas_por_pagina"],
    ("tjmt", "cjsg"): ["quantidade_por_pagina"],
    ("tjpa", "cjsg"): ["query_scope", "buscar_em", "query_type"],
    ("tjpb", "cjsg"): ["nr_processo", "id_classe_judicial"],
    ("tjpe", "cjsg"): ["classe_cnj", "assunto_cnj"],
    ("tjpi", "cjsg"): [],
    ("tjpr", "cjsg"): [],
    ("tjrj", "cjsg"): [],
    ("tjrn", "cjsg"): [
        "nr_processo", "id_classe_judicial", "id_classe", "id_orgao_julgador", "id_relator", "id_colegiado",
    ],
    ("tjro", "cjsg"): ["nr_processo", "magistrado", "classe_judicial"],
    ("tjrr", "cjsg"): ["especie"],
    ("tjrs", "cjsg"): [],
    ("tjsc", "cjsg"): ["campo"],
    ("tjto", "cjsg"): [],
    ("tjto", "cjpg"): [],
    ("tjmg", "cjpg"): ["base"],
    ("trf2", "cjsg"): [],
    ("trf3", "cjsg"): [],
    ("trf4", "cjsg"): [],
    ("trf4", "cjpg"): [],
}


@pytest.mark.parametrize(("sigla", "busca"), _ALIASES_POR_BUSCA)
@pytest.mark.parametrize("sufixo", ["", "_download"])
@responses.activate
def test_aliases_removidos_levantam_typeerror(sigla, busca, sufixo):
    metodo = busca + sufixo
    valor = {"tjsc": "E", "trf3": "2026-01-01", "tjac": "01/01/2024", "tjpr": "01/01/2024"}.get(sigla, "x")
    assert_unknown_kwarg_raises(
        getattr(jus.scraper(sigla), metodo),
        [*ALIASES_REMOVIDOS, *_ALIASES_POR_BUSCA[sigla, busca]],
        "dano moral",
        valor=valor,
        paginas=1,
        rotulo=f"{sigla.upper()}Scraper.{metodo}()",
    )
    assert not responses.calls


_FILTROS_RECUSADOS = [
    ("cjsg", "parametro_bobo", "stm tjac tjal tjam tjce tjms tjsp"),
    ("cjpg", "parametro_bobo", "tjsp"),
    ("cjsg", "kwarg_inventado", "tjba tjdft tjes tjmg tjmt tjpa tjpe tjpi tjpr tjrj tjrn tjro tjrr tjrs tjsc trf3"),
    ("cjsg_download", "kwarg_inventado", "tjmg tjpa tjpi tjpr tjrj tjrn tjro tjrr tjsc trf3"),
    ("cjpg", "kwarg_inventado", "tjes tjmg"),
    ("cjsg", "comarca", "tjes"),
    ("cjsg", "data_julgamento_inicio", "tjba tjrj"),
    ("cjsg", "data_publicacao_inicio", "tjes tjpb tjrj tjrn tjro tjto"),
    ("cjpg", "data_publicacao_inicio", "tjes tjto"),
]


@pytest.mark.parametrize(
    ("sigla", "metodo", "filtro"),
    [(sigla, metodo, filtro) for metodo, filtro, siglas in _FILTROS_RECUSADOS for sigla in siglas.split()],
)
def test_filtro_desconhecido_ou_sem_campo(sigla, metodo, filtro):
    assert_unknown_kwarg_raises(
        getattr(jus.scraper(sigla), metodo), filtro, "dano moral", paginas=1,
        rotulo=f"{sigla.upper()}Scraper.{metodo}()",
    )
