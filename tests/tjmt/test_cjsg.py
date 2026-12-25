"""Integração do ``cjsg`` do TJMT."""
from pathlib import Path

import pandas as pd
import pytest

from juscraper.courts.tjmt.client import TJMTScraper
from juscraper.courts.tjmt.download import _RESPOSTAS
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1


@pytest.mark.integration
class TestCJSGTJMT(CJSGComum):
    raspador = TJMTScraper
    colunas_minimas = (
        "id", "tipo", "ementa", "inteiro_teor", "processo", "classe",
        "assunto", "relator", "orgao_julgador",
        "data_julgamento", "data_publicacao", "uuid",
    )

    def test_busca_simples(self, pagina_1):
        super().test_busca_simples(pagina_1)
        assert pagina_1["ementa"].notnull().all()
        # O acórdão inteiro, de ``documento``, vai além da ementa (#1328).
        com_texto = pagina_1[pagina_1["inteiro_teor"].notna()]
        assert len(com_texto) >= len(pagina_1) / 2
        assert (com_texto["inteiro_teor"].str.len() > com_texto["ementa"].str.len()).all()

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

    # Filtros conferidos na auditoria de 17/12/2026 (#1127): o total cai em relação ao da página 1 crua de
    # ``TERMO`` (fixture ``brutos``), e a página 1 com o filtro só traz o valor na coluna.

    def test_filtro_relator(self, scraper: TJMTScraper, brutos: list) -> None:
        """O nome como a coluna o mostra, com acento; a API casa também sem ele (a auditoria usou "ALAERCIO")."""
        com = scraper.cjsg_download(TERMO, paginas=1, relator="VALMIR ALAÉRCIO DOS SANTOS")
        assert 0 < total_da_pagina_1(_RESPOSTAS["Acordao"], com) < total_da_pagina_1(_RESPOSTAS["Acordao"], brutos)
        assert set(scraper.cjsg_parse(com)["relator"]) == {"VALMIR ALAÉRCIO DOS SANTOS"}

    def test_filtro_tipo_processo(self, scraper: TJMTScraper, brutos: list) -> None:
        com = scraper.cjsg_download(TERMO, paginas=1, tipo_processo="Criminal")
        assert 0 < total_da_pagina_1(_RESPOSTAS["Acordao"], com) < total_da_pagina_1(_RESPOSTAS["Acordao"], brutos)
        assert set(scraper.cjsg_parse(com)["tipo_processo"]) == {"Criminal"}

    def test_filtro_tipo_consulta(self, scraper: TJMTScraper, paginas_1_e_2: pd.DataFrame) -> None:
        """O filtro escolhe a lista, e a conferência é pela coluna ``tipo``, contra a da página sem o filtro.

        Toda resposta traz as duas contagens (acórdãos e monocráticas), com ou sem o filtro (18/12/2026).
        """
        com = scraper.cjsg_download(TERMO, paginas=1, tipo_consulta="DecisaoMonocratica")
        assert set(scraper.cjsg_parse(com)["tipo"]) == {"DecisaoMonocratica"}
        assert set(paginas_1_e_2["tipo"]) == {"Acordao"}

    def test_filtro_thesaurus(self, scraper: TJMTScraper, brutos: list) -> None:
        """O tesauro soma termos à busca, e o total sobe (2.072 para 2.364 em 17/12/2026).

        A resposta não traz coluna que mostre o efeito, e a conferência é só pelo total.
        """
        com = scraper.cjsg_download(TERMO, paginas=1, thesaurus=True)
        assert total_da_pagina_1(_RESPOSTAS["Acordao"], com) > total_da_pagina_1(_RESPOSTAS["Acordao"], brutos)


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
    assert isinstance(com_filtro, list)
    assert isinstance(sem_filtro, list)
    assert 0 < com_filtro[0]["value"][total] < sem_filtro[0]["value"][total]


def _total_acordaos(scraper, pesquisa, **filtros):
    brutos = scraper.cjsg_download(pesquisa, paginas=1, tamanho_pagina=1, **filtros)
    return total_da_pagina_1(_RESPOSTAS["Acordao"], brutos)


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


@pytest.mark.integration
@pytest.mark.parametrize(
    ("processo", "id_documento"),
    [("1014877-78.2019.8.11.0001", 84541950), ("1018595-10.2024.8.11.0001", 274029876)],
    ids=["monocratica-sem-texto", "acordao"],
)
def test_baixar_acordao(tmp_path, processo, id_documento):
    """O PDF chega inteiro, do ``%PDF-`` ao ``%%EOF``, sem refazer a busca."""
    pdf = Path(TJMTScraper().baixar_acordao(processo, id_documento, diretorio=tmp_path)).read_bytes()
    assert pdf.startswith(b"%PDF-")
    assert b"%%EOF" in pdf[-1024:]


@pytest.mark.integration
def test_baixar_acordaos(tmp_path):
    """O ``id`` da busca segue achando o documento na Consulta Processual."""
    tjmt = TJMTScraper()
    df = tjmt.cjsg(TERMO, paginas=1, data_publicacao_inicio="2025-03-10", data_publicacao_fim="2025-03-10")
    baixados = tjmt.baixar_acordaos(df[df["origem"] == "PJe"].head(2), diretorio=tmp_path)
    assert list(baixados["motivo_falha"]) == [None, None]
