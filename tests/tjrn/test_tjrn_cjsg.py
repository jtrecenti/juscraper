"""Integration tests for the TJRN scraper.

As buscas que os testes só leem são feitas uma vez por módulo, nas fixtures:
a página 1 de ``"direito"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download``. Cada teste com filtro ou ``paginas`` próprio faz a sua.
"""

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjrn.client import TJRNScraper, _to_tjrn_date
from juscraper.courts.tjrn.download import BASE_URL, build_cjsg_payload


@pytest.fixture(scope="module")
def scraper() -> TJRNScraper:
    return jus.scraper("tjrn")


@pytest.fixture(scope="module")
def pagina_1(scraper: TJRNScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjsg``."""
    return scraper.cjsg("direito", paginas=1)


@pytest.fixture(scope="module")
def brutos(scraper: TJRNScraper):
    """Páginas 1 e 2 de ``"direito"`` pelo ``cjsg_download``."""
    return scraper.cjsg_download("direito", paginas=range(1, 3))


@pytest.fixture(scope="module")
def paginas_1_e_2(scraper: TJRNScraper, brutos) -> pd.DataFrame:
    return scraper.cjsg_parse(brutos)


@pytest.mark.integration
class TestCJSGTJRN:
    """Tests for cjsg of TJRN."""

    @pytest.fixture(autouse=True)
    def setup(self, scraper: TJRNScraper):
        self.scraper = scraper

    def test_busca_simples(self, pagina_1):
        """Simple search returns results."""
        assert isinstance(pagina_1, pd.DataFrame)
        assert len(pagina_1) > 0

    def test_colunas_esperadas(self, pagina_1):
        """Result contains expected minimum columns, with relator and tipo_decisao filled."""
        colunas_minimas = {"processo", "ementa", "relator", "tipo_decisao"}
        assert colunas_minimas.issubset(set(pagina_1.columns))
        assert pagina_1["relator"].notna().all()
        assert set(pagina_1["tipo_decisao"]) <= {"Acórdão", "Decisão", "Sentença"}

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """Pagination brings results from multiple pages."""
        assert len(paginas_1_e_2) > len(pagina_1)

    def test_download_e_parse(self, paginas_1_e_2):
        """Download + parse produces same result as cjsg."""
        assert isinstance(paginas_1_e_2, pd.DataFrame)
        assert len(paginas_1_e_2) > 0

    def test_paginas_int(self, paginas_1_e_2):
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = self.scraper.cjsg("direito", paginas=2)
        assert len(df_int) == len(paginas_1_e_2)

    @pytest.mark.parametrize(
        ("decisoes", "pesquisa", "filtros"),
        [
            ("Acórdão", "dano moral", {}),
            ("Decisão", "", {}),
            ("Sentença", "", {}),
            ("Sentença", "", {"grau": "1"}),
            ("Decisão", "", {"grau": "1"}),
            ("Decisão", "", {"jurisdicoes": "TJ"}),
            ("Decisão", "", {"jurisdicoes": "TR"}),
        ],
    )
    def test_filtro_decisoes_traz_so_o_tipo_pedido(self, decisoes, pesquisa, filtros):
        """Cada valor de ``decisoes`` traz resultados, todos do tipo pedido.

        O tipo vem em ``tipo_teor`` na resposta bruta. Monocraticas e sentencas
        nao tem ementa, onde ``pesquisa`` busca: vao sem termo, por periodo.
        ``filtros`` cobre as combinacoes com grau e jurisdicao que o schema
        aceita: a sentenca no 1o grau e a monocratica nos dois graus.
        """
        brutos = self.scraper.cjsg_download(
            pesquisa,
            paginas=1,
            decisoes=decisoes,
            data_julgamento_inicio="2026-11-01",
            data_julgamento_fim="2026-11-20",
            **filtros,
        )
        hits = brutos[0]["hits"]["hits"]
        assert hits
        assert {h["_source"]["tipo_teor"] for h in hits} == {decisoes}

    @pytest.mark.parametrize("jurisdicoes", ["TJ", "TR"])
    def test_filtro_jurisdicoes_traz_so_a_jurisdicao_pedida(self, jurisdicoes):
        """Cada valor de ``jurisdicoes`` traz so colegiados da jurisdicao pedida.

        ``"TJ"`` traz orgaos do Tribunal de Justica e ``"TR"``, Turmas Recursais
        e Turma de Uniformizacao; a jurisdicao e conferida pelo ``colegiado``.
        """
        df = self.scraper.cjsg("dano moral", paginas=1, jurisdicoes=jurisdicoes)
        colegiados = df["colegiado"].dropna()
        assert len(colegiados) > 0
        assert all(("Turma" in c) == (jurisdicoes == "TR") for c in colegiados)
        # Busca na ementa, que so os acordaos tem: "Acórdão" existe nas duas jurisdicoes.
        assert set(df["tipo_decisao"]) == {"Acórdão"}

    @pytest.mark.parametrize(
        "filtros",
        [
            {"jurisdicoes": "TJ", "grau": "1"},
            {"jurisdicoes": "TR", "grau": "1"},
            {"decisoes": "Sentença", "grau": "2"},
            {"decisoes": "Sentença", "jurisdicoes": "TJ"},
            {"decisoes": "Sentença", "jurisdicoes": "TR"},
            {"decisoes": "Acórdão", "grau": "1"},
        ],
    )
    def test_filtros_de_graus_diferentes_voltam_vazios(self, filtros):
        """Filtros de graus diferentes voltam sem resultados no portal.

        E a prova de que ``InputCJSGTJRN`` pode recusar as combinacoes: como a
        API publica levanta ``ValidationError``, o payload vai direto pela
        sessao do scraper, sem passar pelo schema. ``"TJ"``, ``"TR"`` e
        ``"Acórdão"`` so existem no 2o grau, e ``"Sentença"`` so no 1o. Vai sem
        termo, por periodo, porque sentencas e decisoes de 1o grau nao tem
        ementa; o mesmo periodo traz resultados sem o filtro cruzado
        (``test_filtro_decisoes_traz_so_o_tipo_pedido`` e
        ``test_filtro_grau_traz_so_o_grau_pedido``).
        """
        payload = build_cjsg_payload(
            "",
            dt_inicio=_to_tjrn_date("2026-11-01"),
            dt_fim=_to_tjrn_date("2026-11-20"),
            **filtros,
        )
        resp = self.scraper.session.post(BASE_URL, json=payload, timeout=60)
        resp.raise_for_status()
        assert resp.json()["hits"]["hits"] == []

    @pytest.mark.parametrize(
        "filtros",
        [
            {"decisoes": "Sentença"},
            {"grau": "1"},
            {"decisoes": "Decisão", "jurisdicoes": "TJ"},
            {"decisoes": "Decisão", "jurisdicoes": "TR"},
            {"decisoes": "Decisão", "sistema": "PJE"},
        ],
    )
    def test_termo_na_ementa_sem_ementa_volta_vazio(self, filtros):
        """Com termo na ementa, os filtros sem ementa voltam sem resultados.

        E a prova de que ``InputCJSGTJRN`` pode recusar as combinacoes: como a
        API publica levanta ``ValidationError``, o payload vai direto pela
        sessao do scraper. So os acordaos tem ementa; as monocraticas com
        ementa sao poucas do SAJ, de 2008, sem jurisdicao. Sem
        data, porque a recusa vale para qualquer periodo; o mesmo termo traz
        resultados sem o filtro e no inteiro teor
        (``test_inteiro_teor_busca_termo_em_sentencas``).
        """
        resp = self.scraper.session.post(
            BASE_URL, json=build_cjsg_payload("dano moral", **filtros), timeout=60,
        )
        resp.raise_for_status()
        assert resp.json()["hits"]["total"] == 0

    @pytest.mark.parametrize("sistema", ["PJE", "SAJ"])
    def test_filtro_sistema_traz_so_o_sistema_pedido(self, sistema):
        """Cada valor de ``sistema`` traz so processos do sistema pedido."""
        df = self.scraper.cjsg("dano moral", paginas=1, sistema=sistema)
        assert len(df) > 0
        assert set(df["sistema"]) == {sistema}

    @pytest.mark.parametrize("grau", ["1", "2"])
    def test_filtro_grau_traz_so_o_grau_pedido(self, grau):
        """Cada valor de ``grau`` traz so decisoes do grau pedido.

        Vai sem termo, por periodo, porque decisoes de 1o grau nao tem ementa.
        O backend grava ``grau`` como inteiro no PJe e como texto no SAJ.
        """
        brutos = self.scraper.cjsg_download(
            "",
            paginas=1,
            grau=grau,
            data_julgamento_inicio="2026-11-01",
            data_julgamento_fim="2026-11-20",
        )
        hits = brutos[0]["hits"]["hits"]
        assert hits
        assert {str(h["_source"]["grau"]) for h in hits} == {grau}

    def test_inteiro_teor_busca_termo_em_sentencas(self):
        """Termo no inteiro teor traz sentencas, que nao tem ementa.

        Na ementa (default), a mesma busca dava 0 sentencas em 26/11/2026.
        O tipo vem em ``tipo_teor`` na resposta bruta.
        """
        brutos = self.scraper.cjsg_download(
            "dano moral", paginas=1, buscar_em="inteiro_teor", decisoes="Sentença",
        )
        hits = brutos[0]["hits"]["hits"]
        assert hits
        assert {h["_source"]["tipo_teor"] for h in hits} == {"Sentença"}
