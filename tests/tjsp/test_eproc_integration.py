"""``fonte="eproc"`` e ``fonte="ambos"`` no ``cjpg`` e no ``cjsg`` do TJSP, contra o eproc de verdade.

As buscas são de dias já publicados (dezembro de 2026) e pequenas: a maior,
de dois dias no Colégio Recursal, tem cerca de 200 decisões e passa pela
divisão por data e por órgão julgador.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from juscraper.common.texto import html_para_texto
from juscraper.courts.tjsp.client import TJSPScraper
from tests._baixar_um import baixar_um
from tests._helpers import datas_da_fonte

pytestmark = pytest.mark.integration

COLEGIO: dict[str, Any] = {
    "pesquisa": "plano de saúde", "segundo_grau": False,
    "data_julgamento_inicio": "01/12/2026", "data_julgamento_fim": "05/12/2026",
}
DIA: dict[str, Any] = {"data_julgamento_inicio": "01/12/2026", "data_julgamento_fim": "01/12/2026"}


def test_cjsg_no_colegio_recursal_traz_o_total_contado(tjsp: TJSPScraper):
    total = tjsp.cjsg(fonte="eproc", count_only=True, **COLEGIO)
    df = tjsp.cjsg(fonte="eproc", **COLEGIO)
    assert total > 0
    assert len(df) == df["id_jurisprudencia"].nunique() == total
    assert set(df["fonte"]) == {"eproc"}
    assert df["processo"].notna().all()


def test_cjsg_nas_duas_instancias_e_a_soma_das_duas(tjsp: TJSPScraper):
    datas = {k: v for k, v in COLEGIO.items() if k.startswith("data_")}
    df = tjsp.cjsg("overbooking", fonte="eproc", **datas)
    assert set(df["instancia"]) == {"segundo_grau", "turma_recursal"}
    por_instancia = {
        "segundo_grau": tjsp.cjsg("overbooking", fonte="eproc", count_only=True, turmas_recursais=False, **datas),
        "turma_recursal": tjsp.cjsg("overbooking", fonte="eproc", count_only=True, segundo_grau=False, **datas),
    }
    assert df["instancia"].value_counts().to_dict() == por_instancia


def test_cjsg_acima_de_100_divide_e_traz_todas(tjsp: TJSPScraper):
    busca: dict[str, Any] = {**COLEGIO, "pesquisa": "dano moral", "data_julgamento_fim": "02/12/2026"}
    total = tjsp.cjsg(fonte="eproc", count_only=True, **busca)
    df = tjsp.cjsg(fonte="eproc", **busca)
    assert total > 100
    assert len(df) == df["id_jurisprudencia"].nunique() == total


def test_cjpg_no_primeiro_grau(tjsp: TJSPScraper):
    df = tjsp.cjpg("usucapião", fonte="eproc", **DIA)
    assert len(df) > 0
    assert df["processo"].notna().all()
    assert df["orgao_julgador"].notna().all()
    assert set(df["data_julgamento"]) == {"01/12/2026"}


def test_ambos_soma_as_duas_fontes(tjsp: TJSPScraper):
    no_esaj = tjsp.cjpg("usucapião", count_only=True, **datas_da_fonte("cjpg", "esaj", DIA))
    no_eproc = tjsp.cjpg("usucapião", fonte="eproc", count_only=True, **DIA)
    datas = datas_da_fonte("cjpg", "ambos", DIA)
    assert tjsp.cjpg("usucapião", fonte="ambos", count_only=True, **datas) == no_esaj + no_eproc


def test_cjsg_download_e_parse_do_eproc(tjsp: TJSPScraper, tmp_path):
    pasta = tjsp.cjsg_download(fonte="eproc", diretorio=tmp_path, **COLEGIO)
    df = tjsp.cjsg_parse(pasta)
    assert len(df) > 0
    assert set(df["fonte"]) == {"eproc"}


def test_cjpg_filtra_pelo_nome_no_eproc(tjsp: TJSPScraper):
    """Cada filtro pelo nome traz o que a faceta contou, e as linhas dele; dois assuntos se somam."""
    facetas = tjsp.listar_facetas_eproc("usucapião", **DIA)
    total = tjsp.cjpg("usucapião", fonte="eproc", count_only=True, **DIA)
    assuntos = facetas[facetas["filtro"] == "assunto_eproc"].head(2)
    nomes = assuntos["valor"].tolist()
    filtrado = tjsp.cjpg("usucapião", fonte="eproc", assunto_eproc=nomes, count_only=True, **DIA)
    assert filtrado == assuntos["n"].sum() < total
    vara, classe, relator = (
        facetas[facetas["filtro"] == filtro].iloc[0] for filtro in ("vara_eproc", "classe_eproc", "relator_eproc")
    )
    da_vara = tjsp.cjpg("usucapião", fonte="eproc", vara_eproc=vara["valor"], **DIA)
    assert (set(da_vara["orgao_julgador"]), len(da_vara)) == ({vara["valor"]}, vara["n"])
    assert tjsp.cjpg("usucapião", fonte="eproc", classe_eproc=classe["valor"], count_only=True, **DIA) == classe["n"]
    do_juiz = tjsp.cjpg("usucapião", fonte="eproc", relator_eproc=relator["valor"], **DIA)
    assert len(do_juiz) == relator["n"]


def test_cjpg_so_sentencas_no_eproc(tjsp: TJSPScraper):
    df = tjsp.cjpg("usucapião", fonte="eproc", tipo_decisao="sentenca", **DIA)
    assert set(df["tipo_documento"]) == {"Sentença"}


def test_cjsg_filtra_pelo_nome_no_eproc(tjsp: TJSPScraper):
    facetas = tjsp.listar_facetas_eproc(grau="2", **COLEGIO)
    orgao, classe, assunto, relator = (
        facetas[facetas["filtro"] == filtro].iloc[0]
        for filtro in ("orgao_julgador_eproc", "classe_eproc", "assunto_eproc", "relator_eproc")
    )
    do_orgao = tjsp.cjsg(fonte="eproc", orgao_julgador_eproc=orgao["valor"], **COLEGIO)
    assert (set(do_orgao["orgao_julgador"]), len(do_orgao)) == ({orgao["valor"]}, orgao["n"])
    assert tjsp.cjsg(fonte="eproc", classe_eproc=classe["valor"], count_only=True, **COLEGIO) == classe["n"]
    assert tjsp.cjsg(fonte="eproc", assunto_eproc=assunto["valor"], count_only=True, **COLEGIO) == assunto["n"]
    assert tjsp.cjsg(fonte="eproc", relator_eproc=relator["valor"], count_only=True, **COLEGIO) == relator["n"]


@pytest.mark.parametrize("so_colegio", [False, True], ids=["segundo-grau", "colegio-recursal"])
def test_inteiro_teor_dos_acordaos_vai_do_relatorio_ao_resultado(tjsp: TJSPScraper, tmp_path, so_colegio):
    busca: dict[str, Any] = {**COLEGIO, "segundo_grau": not so_colegio, "turmas_recursais": so_colegio}
    cjsg = tjsp.cjsg(fonte="eproc", paginas=1, **busca).head(3)

    lote = tjsp.baixar_acordaos(cjsg, diretorio=tmp_path)

    assert len(lote) == 3
    assert lote["motivo_falha"].isna().all()
    for linha in lote.to_dict("records"):
        texto = " ".join((html_para_texto(Path(linha["caminho_acordao"]).read_bytes().decode("latin-1")) or "").split())
        assert linha["processo"] in texto
        assert "RELATÓRIO" in texto
        assert " ".join(linha["decisao"].split())[:80] in texto
    assert baixar_um(
        tjsp.baixar_acordaos, tmp_path, id_jurisprudencia=cjsg["id_jurisprudencia"].iloc[0], fonte="eproc"
    ) == lote["caminho_acordao"].iloc[0]
