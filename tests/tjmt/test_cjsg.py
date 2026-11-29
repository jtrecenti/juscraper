"""Integração do ``cjsg`` do TJMT.

As buscas que os testes só leem são feitas uma vez por módulo, nas fixtures:
a página 1 de ``"direito"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download``. Cada teste com filtro ou ``paginas`` próprio faz a sua.
"""
import pandas as pd
import pytest

from juscraper.courts.tjmt.client import TJMTScraper


@pytest.fixture(scope="module")
def scraper() -> TJMTScraper:
    return TJMTScraper()


@pytest.fixture(scope="module")
def pagina_1(scraper: TJMTScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjsg``."""
    return scraper.cjsg("direito", paginas=1)


@pytest.fixture(scope="module")
def brutos(scraper: TJMTScraper):
    """Páginas 1 e 2 de ``"direito"`` pelo ``cjsg_download``."""
    return scraper.cjsg_download("direito", paginas=range(1, 3))


@pytest.fixture(scope="module")
def paginas_1_e_2(scraper: TJMTScraper, brutos) -> pd.DataFrame:
    return scraper.cjsg_parse(brutos)


@pytest.mark.integration
def test_cjsg_basic_dataframe(pagina_1):
    assert isinstance(pagina_1, pd.DataFrame)
    assert not pagina_1.empty
    assert {"ementa", "processo", "relator"}.issubset(set(pagina_1.columns))
    assert pagina_1["ementa"].notnull().all()


@pytest.mark.integration
def test_cjsg_colunas_esperadas(pagina_1):
    colunas_minimas = {
        "id", "tipo", "ementa", "processo", "classe",
        "assunto", "relator", "orgao_julgador",
        "data_julgamento", "data_publicacao", "uuid",
    }
    assert colunas_minimas.issubset(set(pagina_1.columns))
    assert pagina_1["uuid"].notna().all()


@pytest.mark.integration
def test_cjsg_paginacao(pagina_1, paginas_1_e_2):
    assert len(paginas_1_e_2) > len(pagina_1)


@pytest.mark.integration
def test_cjsg_paginas_int(scraper: TJMTScraper, paginas_1_e_2):
    df_int = scraper.cjsg("direito", paginas=2)
    assert len(df_int) == len(paginas_1_e_2)


@pytest.mark.integration
def test_cjsg_download_e_parse(brutos, paginas_1_e_2):
    assert isinstance(brutos, list)
    assert len(brutos) > 0
    assert isinstance(paginas_1_e_2, pd.DataFrame)
    assert len(paginas_1_e_2) > 0
    assert "ementa" in paginas_1_e_2.columns


@pytest.mark.integration
@pytest.mark.parametrize(
    ("tipo_consulta", "total"),
    [("Acordao", "countAcordaoDocumento"), ("DecisaoMonocratica", "countDecisaoMonocratica")],
)
def test_cjsg_filtro_classe(tipo_consulta, total):
    """``classe`` restringe a busca à classe pedida e reduz o total (#493)."""
    scraper = TJMTScraper()
    busca = {"pesquisa": "dano moral", "paginas": 1, "tipo_consulta": tipo_consulta}
    com_filtro = scraper.cjsg_download(classe="Agravo de Instrumento", **busca)
    classes = set(scraper.cjsg_parse(com_filtro)["classe"].str.upper())
    assert classes == {"AGRAVO DE INSTRUMENTO"}
    sem_filtro = scraper.cjsg_download(tamanho_pagina=1, **busca)
    assert 0 < com_filtro[0]["value"][total] < sem_filtro[0]["value"][total]


def _total_acordaos(scraper, pesquisa, **filtros):
    return scraper.cjsg_download(pesquisa, paginas=1, tamanho_pagina=1, **filtros)[0]["value"]["countAcordaoDocumento"]


@pytest.mark.integration
def test_cjsg_lista_de_classes_soma_as_classes():
    """A API soma as classes da lista."""
    scraper = TJMTScraper()
    classes = ["Apelação Cível", "Agravo de Instrumento"]
    partes = [_total_acordaos(scraper, "dano moral", classe=classe) for classe in classes]
    assert all(partes)
    assert _total_acordaos(scraper, "dano moral", classe=classes) == sum(partes)


@pytest.mark.integration
def test_cjsg_classe_com_virgula_no_nome():
    """A classe com vírgula no nome é filtrada inteira, e soma numa lista."""
    scraper = TJMTScraper()
    nome = "Exceção de Incompetência, Suspeição e Impedimento"
    df = scraper.cjsg("suspeição", paginas=1, classe=[nome])
    assert set(df["classe"].str.upper()) == {nome.upper()}
    so_ela = _total_acordaos(scraper, "suspeição", classe=[nome])
    apelacao = _total_acordaos(scraper, "suspeição", classe="Apelação Cível")
    assert _total_acordaos(scraper, "suspeição", classe=["Apelação Cível", nome]) == so_ela + apelacao


@pytest.mark.integration
def test_cjsg_orgao_julgador_com_ordinal():
    """O "ª" do nome do órgão chega à API como está."""
    df = TJMTScraper().cjsg(
        "recurso",
        paginas=1,
        orgao_julgador="Regime de Cooperação da 2ª Câmara de Direito Público",
    )
    assert not df.empty


if __name__ == "__main__":
    pytest.main([__file__])
