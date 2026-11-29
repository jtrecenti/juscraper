"""Integração do ``cjsg`` do TJMT.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pytest

from juscraper.courts.tjmt.client import TJMTScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJMT(CJSGComum[TJMTScraper]):
    sigla = "tjmt"
    colunas_minimas = (
        "id", "tipo", "ementa", "processo", "classe",
        "assunto", "relator", "orgao_julgador",
        "data_julgamento", "data_publicacao", "uuid",
    )

    def test_busca_simples(self, pagina_1):
        super().test_busca_simples(pagina_1)
        assert pagina_1["ementa"].notnull().all()

    def test_colunas_esperadas(self, pagina_1):
        super().test_colunas_esperadas(pagina_1)
        assert pagina_1["uuid"].notna().all()

    def test_download_e_parse(self, paginas_1_e_2):
        super().test_download_e_parse(paginas_1_e_2)
        assert "ementa" in paginas_1_e_2.columns

    def test_download_devolve_lista(self, brutos):
        """O ``cjsg_download`` devolve a lista crua, uma resposta por página."""
        assert isinstance(brutos, list)
        assert len(brutos) > 0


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
