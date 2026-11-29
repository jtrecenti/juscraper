"""Integration tests for the TJRR scraper.

As buscas que os testes só leem são feitas uma vez por módulo, nas fixtures:
a página 1 de ``"direito"`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download``. Cada teste com filtro ou ``paginas`` próprio faz a sua.
"""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjrr.client import TJRRScraper


@pytest.fixture(scope="module")
def scraper() -> TJRRScraper:
    return jus.scraper("tjrr")


@pytest.fixture(scope="module")
def pagina_1(scraper: TJRRScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjsg``."""
    return scraper.cjsg("direito", paginas=1)


@pytest.fixture(scope="module")
def brutos(scraper: TJRRScraper):
    """Páginas 1 e 2 de ``"direito"`` pelo ``cjsg_download``."""
    return scraper.cjsg_download("direito", paginas=range(1, 3))


@pytest.fixture(scope="module")
def paginas_1_e_2(scraper: TJRRScraper, brutos) -> pd.DataFrame:
    return scraper.cjsg_parse(brutos)


@pytest.mark.integration
class TestCJSGTJRR:
    """Tests for cjsg of TJRR."""

    def test_busca_simples(self, pagina_1):
        """Simple search returns results."""
        assert isinstance(pagina_1, pd.DataFrame)
        assert len(pagina_1) > 0

    def test_colunas_esperadas(self, pagina_1):
        """Result contains minimum expected columns."""
        colunas_minimas = {"processo", "ementa", "relator"}
        assert colunas_minimas.issubset(set(pagina_1.columns))

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """Pagination brings *new* results from page 2, not a re-fetch of page 1.

        Asserting *new* processos (not just a larger count) pins the cursor
        actually advancing — a plain ``len(df_p2) > len(df_p1)`` passes even
        when page 2 merely repeats page 1's rows. This was the issue #287
        layer-2 bug (the backend ignored ``_first`` when the AJAX POST omitted
        the full results-form context); now fixed in ``_paginate``.
        """
        assert len(paginas_1_e_2) > len(pagina_1)
        novos = set(paginas_1_e_2["processo"]) - set(pagina_1["processo"])
        assert novos, "página 2 não trouxe processos novos (paginação presa)"

    def test_paginacao_traz_decisoes_monocraticas(self, scraper: TJRRScraper):
        """A página 2 traz as duas tabelas, acórdãos e monocráticas (#319).

        Antes, só a tabela de acórdãos era paginada, e a página 2 trazia 10
        linhas. "dano moral" tem centenas de páginas nas duas tabelas.
        """
        brutos = scraper.cjsg_download("dano moral", paginas=[2])
        assert "dataTablePesquisa2" in brutos[0]
        assert len(scraper.cjsg_parse(brutos)) == 20

    def test_download_e_parse(self, paginas_1_e_2):
        """Download + parse produces same result as cjsg."""
        assert isinstance(paginas_1_e_2, pd.DataFrame)
        assert len(paginas_1_e_2) > 0

    def test_paginas_int(self, scraper: TJRRScraper, paginas_1_e_2):
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = scraper.cjsg("direito", paginas=2)
        assert len(df_int) == len(paginas_1_e_2)

    @pytest.mark.usefixtures("pagina_1")
    def test_segunda_busca_na_mesma_instancia_respeita_os_filtros(self, scraper: TJRRScraper):
        """A segunda busca não devolve os resultados da primeira.

        Com o ``JSESSIONID`` da busca anterior, o portal ignorava a busca nova
        e repetia os resultados antigos, sem aviso. A instância do módulo já
        buscou antes, no mínimo a página 1 de ``"direito"`` sem filtro de
        data, que traz julgamentos fora do intervalo pedido aqui.
        """
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="01/01/2024",
            data_julgamento_fim="30/06/2024",
            paginas=1,
        )
        assert len(df) > 0
        datas = pd.to_datetime(df["data_julgamento"]).dropna()
        assert len(datas) > 0
        assert datas.between("2024-01-01", "2024-06-30").all()
