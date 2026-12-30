import pandas as pd
import pytest
from bs4 import BeautifulSoup

from juscraper.courts.tjpr import parse as tjpr_parse
from juscraper.courts.tjpr.client import TJPRScraper
from tests._baixar_um import baixar_um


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
    mesmo. O lado sem o filtro é a página crua lida pelo ``cjsg_parse`` do módulo, que não faz pedido:
    o padrão é ``False``.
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

    As ementas completas vêm no mesmo pedido do texto.
    """
    scraper = TJPRScraper()
    brutos = scraper.cjsg_download("consumidor", paginas=1, incluir_inteiro_teor=True)
    assert isinstance(brutos, list)
    df = tjpr_parse.cjsg_parse(brutos)
    com_texto = df[df["inteiro_teor"].notna()]
    assert not df["ementa"].str.contains(r"\.\.\.$", na=False).any()

    assert set(df["tipo_decisao"]) <= {"Acórdão", "Decisão monocrática"}
    assert df["id_documento"].is_unique
    assert len(com_texto) > 0
    assert com_texto["inteiro_teor"].str.len().median() > 2000

    baixados = scraper.baixar_acordaos(com_texto.head(1), diretorio=tmp_path)
    assert baixados["motivo_falha"].isna().all(), baixados["motivo_falha"].tolist()
    # O arquivo que já está na pasta volta sem pedido.
    assert baixar_um(
        scraper.baixar_acordaos, tmp_path, id_documento=com_texto["id_documento"].iloc[0]
    ) == baixados["caminho_acordao"].iloc[0]


@pytest.mark.integration
def test_buscar_em_inteiro_teor_inclui_a_busca_na_ementa():
    """No inteiro teor vêm todas as da ementa e as monocráticas sem ementa, num pedido só de completar.

    "Quilombola" julgada no 1º semestre de 2025, em 26/12/2026: nenhuma decisão na ementa e 5 no inteiro teor.
    """
    scraper = TJPRScraper()
    pedidos = []
    scraper.session.hooks["response"].append(lambda resp, *_a, **_k: pedidos.append(resp.url))
    datas = {"data_julgamento_inicio": "01/01/2025", "data_julgamento_fim": "30/06/2025"}
    na_ementa = scraper.cjsg("quilombola", paginas=1, **datas)
    pedidos.clear()
    no_teor = scraper.cjsg("quilombola", paginas=1, buscar_em="inteiro_teor", **datas)

    assert set(na_ementa["id_documento"]) < set(no_teor["id_documento"])
    assert "Decisão monocrática" in set(no_teor["tipo_decisao"])
    assert len(pedidos) == 3  # a home, a busca e as ementas


@pytest.mark.integration
def test_cjsg_numero_processo():
    """O campo do número só traz o processo, que o número no termo não acha (27/12/2026)."""
    df = TJPRScraper().cjsg("", numero_processo="0002216-78.2021.8.16.0000")

    assert set(df["processo"]) == {"0002216-78.2021.8.16.0000"}
