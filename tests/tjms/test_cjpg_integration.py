"""Integração do ``cjpg``, do download da sentença e das árvores de 1º grau do TJMS contra o portal (#487).

O ``esaj.tjms.jus.br`` não responde a IP de datacenter: rodar de IP
residencial, com ``uv run pytest tests/tjms/test_cjpg_integration.py -m integration``.
"""
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjms.client import TJMSScraper
from tests._baixar_um import baixar_um
from tests._cjsg_integracao import FiltrosDoCjpgEsaj, conferir_relator_do_cjpg
from tests.tjsp._arvore_integration import ARVORE_COLUNAS


@pytest.fixture(scope="module")
def scraper(tmp_path_factory) -> TJMSScraper:
    return jus.scraper("tjms", download_path=str(tmp_path_factory.mktemp("tjms")))


@pytest.fixture(scope="module")
def cjpg_dano_moral(scraper: TJMSScraper) -> pd.DataFrame:
    """Páginas 1 e 2 de ``"dano moral"`` no cjpg, lidas pela paginação e pelo download da sentença."""
    return scraper.cjpg("dano moral", paginas=range(1, 3))


@pytest.mark.integration
def test_cjpg_pagina_e_conta(scraper: TJMSScraper, cjpg_dano_moral):
    df = cjpg_dano_moral
    n = scraper.cjpg("dano moral", count_only=True)
    assert len(df) > 10
    assert set(df.columns) >= {"processo", "inteiro_teor", "nm_alias"}
    assert df[["cd_processo", "cd_foro", "cd_documento"]].notna().all().all()
    assert n >= len(df)


@pytest.mark.integration
def test_baixar_sentencas_da_primeira_linha_do_cjpg(scraper: TJMSScraper, cjpg_dano_moral):
    """Os quatro códigos do cjpg levam ao PDF da sentença, sem login nem captcha."""
    resultado = scraper.baixar_sentencas(cjpg_dano_moral.head(1))
    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_sentenca"].iloc[0]).read_bytes().startswith(b"%PDF")


@pytest.mark.integration
def test_baixar_sentenca_pelos_codigos_da_primeira_linha(scraper: TJMSScraper, cjpg_dano_moral, tmp_path):
    linha = cjpg_dano_moral.iloc[0]
    caminho = baixar_um(
        scraper.baixar_sentencas,
        str(tmp_path),
        cd_processo=linha.cd_processo,
        cd_foro=linha.cd_foro,
        cd_documento=linha.cd_documento,
        nm_alias=linha.nm_alias,
    )
    assert Path(caminho).read_bytes().startswith(b"%PDF")


@pytest.mark.integration
def test_arvores_de_primeiro_grau():
    """As árvores do formulário do cjpg respondem no TJMS, no formato das do TJSP."""
    scraper = jus.scraper("tjms")

    classes = scraper.listar_classes(grau="1")
    assuntos = scraper.listar_assuntos(grau="1")
    varas = scraper.listar_varas()

    for arvore in (classes, assuntos, varas):
        assert set(arvore.columns) == ARVORE_COLUNAS
        assert arvore["selecionavel"].sum() > 0
    assert len(classes) > 50
    assert varas["caminho"].str.contains("Campo Grande").any()


@pytest.mark.integration
def test_relator_do_cjpg(scraper: TJMSScraper):
    """O magistrado (``relator``, de ``listar_relatores(grau="1")``) filtra o cjpg; ids conferidos em 17/12/2026."""
    conferir_relator_do_cjpg(
        scraper,
        (("17376", "Felipe Brigido Lage"), ("13486", "Francisco Soliman")),
        "01/03/2025",
        "15/03/2025",
    )


@pytest.mark.integration
class TestFiltrosDoCjpgTJMS(FiltrosDoCjpgEsaj):
    """Ids conferidos em 22/12/2026, nas sentenças de 10/03/2025."""

    dia = "10/03/2025"
    classes = (("8475", "Procedimento Comum Cível"), ("8631", "Ação Penal - Procedimento Ordinário"))
    assuntos = (("4703", "Defeito, nulidade ou anulação"), ("3572", "Desobediência"))
    varas = (("15-2", "2ª Vara"), ("110-4", "4ª Vara do Juizado Especial -  Fazenda Pública"))
