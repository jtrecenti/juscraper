"""Tabela ``partes`` do ``cpopg`` nos tribunais eSAJ: a lista completa de partes e a marca "Réu Preso".

Quando o processo tem mais partes do que a página mostra de início, o eSAJ põe
a lista completa em ``table#tableTodasPartes``, escondida até o clique em
"Mais", e a ``table#tablePartesPrincipais`` fica só com as primeiras. Os
samples são de ``tests/fixtures/capture/`` (``capture_cpopg_partes``), sem as
movimentações; no TJSP, a página da busca não as traz, e o parser avisa.

Adaptado do ``ler_partes`` do tjsp-criminal, de Thaís Lima (@thaislimaf).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from juscraper.core.html import parse_html
from juscraper.courts._esaj.cpopg_parse import cpopg_parse_manager, cpopg_parse_single_html
from tests._esaj._cpopg import SEM_MOVIMENTACOES, ler
from tests._helpers import load_sample
from tests.fixtures.capture._esaj_cpopg import linhas_de_partes


def _partes(sigla: str, sample: str):
    return ler(sigla, sample)["partes"]


@pytest.mark.parametrize(
    ("sigla", "sample", "principal", "tipos"),
    [
        pytest.param(
            "tjsp", "show_principal.html", 2, ["Reqte"] * 9 + ["Reqda"],
            id="tjsp-civel", marks=SEM_MOVIMENTACOES,
        ),
        pytest.param(
            "tjsp", "search_reu_preso.html", 3, ["Autor", "Réu", "Réu", "Réu", "Testemunha/C", "Testemunha/C"],
            id="tjsp-criminal", marks=SEM_MOVIMENTACOES,
        ),
        pytest.param("tjal", "search.html", 2, ["Autor", "Réu", "Réu"], id="tjal-civel"),
        pytest.param(
            "tjal", "search_reu_preso.html", 4, ["Indiciante", "Autor", "Indiciado", "Testemunha", "Testemunha"],
            id="tjal-criminal",
        ),
        pytest.param("tjac", "search_todas_as_partes.html", 2, ["Autora", "Réu", "Réu", "Réu"], id="tjac"),
        pytest.param("tjam", "search_todas_as_partes.html", 2, ["Requerente", "Requerido", "Requerido"], id="tjam"),
        pytest.param(
            "tjce", "search_todas_as_partes.html", 5,
            ["Ministerio Publ", "Réu", "Réu", "Réu", "Terceiro", "Vítima", "Aut Pl"],
            id="tjce",
        ),
    ],
)
def test_partes_vem_da_lista_completa(sigla, sample, principal, tipos):
    """Todas as partes da ``tableTodasPartes``, na ordem dela, e não só as da tabela principal."""
    assert linhas_de_partes(parse_html(load_sample(sigla, f"cpopg/{sample}")), "tablePartesPrincipais") == principal

    partes = _partes(sigla, sample)

    assert partes["tipo"].tolist() == tipos
    assert len(partes) > principal
    assert partes["nome"].ne("").all()


@SEM_MOVIMENTACOES
def test_tjsp_reu_preso_vira_coluna_sem_o_texto_da_marca():
    """Os três réus têm a marca "Réu Preso"; o autor e as testemunhas, não. A marca não entra no nome."""
    partes = _partes("tjsp", "search_reu_preso.html")

    assert partes[["tipo", "reu_preso"]].values.tolist() == [
        ["Autor", False], ["Réu", True], ["Réu", True], ["Réu", True], ["Testemunha/C", False], ["Testemunha/C", False],
    ]
    assert partes["reu_preso"].map(type).eq(bool).all()
    assert partes["nome"].tolist() == [
        "Justiça Pública", "Parte Ficticia 1", "Parte Ficticia 3", "Parte Ficticia 4",
        "Parte Ficticia 2", "Parte Ficticia 5",
    ]
    assert partes["advogados"].tolist() == [
        [],
        ["DEFENSORIA PUBLICA ESTADO DE SÃO PAULO"],
        ["DEFENSORIA PUBLICA ESTADO DE SÃO PAULO"],
        ["Advogado Ficticio 1"],
        [],
        [],
    ]


@SEM_MOVIMENTACOES
def test_reu_preso_sai_booleano_na_pasta_com_um_processo_sem_partes(tmp_path):
    """O processo sem partes não muda o tipo da coluna, que saía ``object`` no pandas 3."""
    pagina = load_sample("tjsp", "cpopg/search_reu_preso.html")
    (tmp_path / "com_partes.html").write_text(pagina, encoding="utf-8")
    sem_partes = pagina.replace("tableTodasPartes", "x").replace("tablePartesPrincipais", "x")
    (tmp_path / "sem_partes.html").write_text(sem_partes, encoding="utf-8")

    partes = cpopg_parse_manager(str(tmp_path), "TJSPScraper.cpopg_parse")["partes"]

    assert {Path(caminho).name for caminho in partes["file_path"]} == {"com_partes.html"}
    assert partes["reu_preso"].dtype == bool


def test_tjal_reu_preso_vira_coluna_sem_o_texto_da_marca():
    partes = _partes("tjal", "search_reu_preso.html")

    assert partes["reu_preso"].tolist() == [False, False, True, False, False]
    indiciado = partes.iloc[2]
    assert indiciado["nome"] == "Parte Ficticia 1"
    assert indiciado["advogados"] == [
        "Defensoria Pública do Estado de Alagoas", "Advogado Ficticio 1", "Advogado Ficticio 2",
    ]


@pytest.mark.parametrize(
    ("sigla", "sample"),
    [
        pytest.param("tjsp", "show_principal.html", marks=SEM_MOVIMENTACOES),
        ("tjac", "search_todas_as_partes.html"),
        ("tjam", "search_todas_as_partes.html"),
        ("tjce", "search_todas_as_partes.html"),
    ],
)
def test_sem_a_marca_reu_preso_sai_false(sigla, sample):
    assert not _partes(sigla, sample)["reu_preso"].any()


@SEM_MOVIMENTACOES
def test_tjsp_reu_oculto_deixa_a_defesa_em_linha_solta():
    """Processo extinto em que o TJSP não mostra o réu: sobram o Autor e o advogado, numa linha de parte.

    O advogado sai em ``nome``, com ``tipo`` "Advogado" e ``advogados`` vazio, como
    se fosse uma parte (``docs/condutas-dos-sistemas.md``).
    """
    partes = _partes("tjsp", "search_reu_oculto.html")

    assert partes[["tipo", "nome"]].values.tolist() == [
        ["Autor", "Justiça Pública"], ["Advogado", "Parte Ficticia 1"], ["Advogado", "Parte Ficticia 1"],
    ]
    assert partes["advogados"].tolist() == [[], [], []]
    assert not partes["reu_preso"].any()


@SEM_MOVIMENTACOES
def test_lista_completa_vazia_cai_na_principal(tmp_path):
    """Com a ``tableTodasPartes`` sem linhas de parte, valem as partes da tabela principal."""
    html = load_sample("tjsp", "cpopg/show_principal.html")
    inicio = html.index('<table id="tableTodasPartes"')
    fim = html.index("</table>", inicio)
    arquivo = tmp_path / "processo.html"
    arquivo.write_text(html[:inicio] + '<table id="tableTodasPartes">' + html[fim:], encoding="utf-8")

    partes = cpopg_parse_single_html(str(arquivo))["partes"]

    assert partes[["tipo", "nome"]].values.tolist() == [
        ["Reqte", "Autor Um"], ["Reqda", "AZUL LINHAS AÉREAS BRASILEIRAS"],
    ]
