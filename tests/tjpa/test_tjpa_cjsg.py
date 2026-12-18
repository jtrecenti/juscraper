"""Integration tests for the TJPA scraper."""
import pandas as pd
import pytest

from juscraper.courts.tjpa.client import TJPAScraper
from juscraper.courts.tjpa.download import _RESPOSTA
from tests._cjsg_integracao import CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1


@pytest.mark.integration
class TestCJSGTJPA(CJSGComum):
    """Tests for cjsg of TJPA."""

    raspador = TJPAScraper
    colunas_minimas = ("processo", "ementa", "relator", "data_julgamento")

    def test_filtro_data(self, scraper: TJPAScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-06-30",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    # Filtros conferidos na auditoria de 17/12/2026 (#1127): o total (``data.totalElements``) cai em relação ao
    # da mesma busca sem o filtro, e a página 1 com o filtro só traz o valor na coluna. O termo é "pix", que fica
    # abaixo do teto de 10.000 da contagem (1.442 em 18/12/2026), sem janela de data, que perde as monocráticas.

    @pytest.fixture(scope="class")
    @classmethod
    def total_pix(cls, scraper: TJPAScraper) -> int:
        return total_da_pagina_1(_RESPOSTA, scraper.cjsg_download("pix", paginas=1))

    def test_filtro_relator(self, scraper: TJPAScraper, total_pix: int):
        relator = "LUANA DE NAZARETH AMARAL HENRIQUES SANTALICES"
        com = scraper.cjsg_download("pix", paginas=1, relator=relator)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assert set(scraper.cjsg_parse(com)["relator"].str.upper()) == {relator}

    def test_filtro_orgao_julgador_colegiado(self, scraper: TJPAScraper, total_pix: int):
        com = scraper.cjsg_download("pix", paginas=1, orgao_julgador_colegiado="2ª Turma de Direito Privado")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assert set(scraper.cjsg_parse(com)["orgao_julgador_colegiado"]) == {"2ª Turma de Direito Privado"}

    def test_filtro_classe(self, scraper: TJPAScraper, total_pix: int):
        com = scraper.cjsg_download("pix", paginas=1, classe="APELAÇÃO CÍVEL")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assert set(scraper.cjsg_parse(com)["classe"].str.upper()) == {"APELAÇÃO CÍVEL"}

    def test_filtro_assunto(self, scraper: TJPAScraper, total_pix: int):
        """O processo tem vários assuntos; o pedido é um deles."""
        com = scraper.cjsg_download("pix", paginas=1, assunto="Perdas e Danos")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assuntos = scraper.cjsg_parse(com)["assunto"]
        assert len(assuntos) > 0
        assert assuntos.str.contains("Perdas e Danos", na=False).all()

    def test_filtro_tipo(self, scraper: TJPAScraper, total_pix: int):
        com = scraper.cjsg_download("pix", paginas=1, tipo=["decisão monocrática"])
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assert set(scraper.cjsg_parse(com)["tipo"]) == {"Decisão Monocrática"}

    def test_filtro_origem(self, scraper: TJPAScraper, total_pix: int):
        """O padrão é só o Tribunal de Justiça; somar as turmas recursais faz o total subir.

        As turmas recursais têm poucos acórdãos com "pix" (a auditoria achou 1), e a página 1 pode vir só do
        Tribunal de Justiça: a página confere que cada origem é uma das pedidas.
        """
        origens = ["tribunal de justiça do estado do pará", "turmas recursais dos juizados especiais"]
        com = scraper.cjsg_download("pix", paginas=1, origem=origens)
        assert total_da_pagina_1(_RESPOSTA, com) > total_pix
        origens_da_pagina = scraper.cjsg_parse(com)["origem"]
        assert len(origens_da_pagina) > 0
        assert set(origens_da_pagina.str.lower()) <= set(origens)
