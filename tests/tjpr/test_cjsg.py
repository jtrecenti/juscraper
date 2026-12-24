import pandas as pd
import pytest
from bs4 import BeautifulSoup

from juscraper.courts.tjpr import parse as tjpr_parse
from juscraper.courts.tjpr.client import TJPRScraper


@pytest.mark.integration
def test_cjsg_download_and_parse():
    scraper = TJPRScraper()
    htmls = scraper.cjsg_download(pesquisa="direito civil", paginas=1)
    assert isinstance(htmls, list)
    assert len(htmls) == 1
    html = htmls[0]
    assert "html" in html.lower() or "DOCTYPE" in html[:100]
    df = scraper.cjsg_parse(htmls)
    assert not df.empty, (
        "DataFrame vazio; tabelas no HTML: "
        f"{len(BeautifulSoup(html, 'html.parser').find_all('table'))}. "
        f"Início do HTML:\n{html[:10000]}"
    )
    for col in ["processo", "orgao_julgador", "relator", "data_julgamento", "ementa"]:
        assert col in df.columns
    assert df["ementa"].str.len().max() > 0


@pytest.mark.integration
def test_cjsg_interface():
    scraper = TJPRScraper()
    df = scraper.cjsg(pesquisa="direito civil", paginas=1)
    assert isinstance(df, pd.DataFrame)
    assert not df.empty, "DataFrame vazio na interface cjsg."
    assert "ementa" in df.columns
    assert df["ementa"].str.len().max() > 0


@pytest.mark.integration
def test_cjsg_incluir_corte_idh():
    """``incluir_corte_idh`` só põe de volta as linhas da Corte IDH, que o portal mistura à página do TJ.

    O filtro é aplicado no parse, sem mudar o pedido, e a conferência é pelas linhas da página 1. Na auditoria
    de 17/12/2026 (#1127), 40 linhas sem e 50 com, 10 delas "Corte IDH"; em 18/12/2026, "dano moral" deu o
    mesmo. O lado sem o filtro é a página crua lida pelo ``cjsg_parse`` do módulo, sem ``buscar_ementa``: o padrão
    é ``False``, e o parse não busca as ementas completas, que este teste não confere.
    """
    scraper = TJPRScraper()
    brutos = scraper.cjsg_download("dano moral", paginas=1)
    assert isinstance(brutos, list)
    sem = tjpr_parse.cjsg_parse(brutos)
    com = scraper.cjsg("dano moral", paginas=1, incluir_corte_idh=True)

    assert len(sem) > 0
    assert "fonte" not in sem.columns
    corte_idh = com["fonte"] == "Corte IDH"
    assert corte_idh.sum() > 0
    assert set(com.loc[~corte_idh, "fonte"]) == {"TJPR"}
    assert (~corte_idh).sum() == len(sem)


@pytest.mark.integration
def test_inteiro_teor_e_arquivo(tmp_path):
    """O texto das decisões de uma página, num pedido só, e o arquivo de uma delas, em 2 pedidos.

    A página crua é lida pelo ``cjsg_parse`` do módulo, sem ``buscar_ementa``: o CloudFront do portal limita os
    pedidos por IP, e as ementas completas custariam até 40.
    """
    scraper = TJPRScraper()
    brutos = scraper.cjsg_download("consumidor", paginas=1, incluir_inteiro_teor=True)
    assert isinstance(brutos, list)
    df = tjpr_parse.cjsg_parse(brutos)
    com_texto = df[df["inteiro_teor"].notna()]

    assert set(df["tipo_decisao"]) <= {"Acórdão", "Decisão monocrática"}
    assert df["id_documento"].is_unique
    assert len(com_texto) > 0
    assert com_texto["inteiro_teor"].str.len().median() > 2000

    baixados = scraper.baixar_acordaos(com_texto.head(1), diretorio=tmp_path)
    assert baixados["motivo_falha"].isna().all(), baixados["motivo_falha"].tolist()
    # O arquivo que já está na pasta volta sem pedido.
    assert scraper.baixar_acordao(com_texto["id_documento"].iloc[0], tmp_path) == baixados["caminho_acordao"].iloc[0]
