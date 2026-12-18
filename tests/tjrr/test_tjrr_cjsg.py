"""Integration tests for the TJRR scraper."""
import pandas as pd
import pytest

from juscraper.core.html import parse_html
from juscraper.courts.tjrr.client import TJRRScraper
from juscraper.courts.tjrr.download import _datatables_with_pages
from tests._cjsg_integracao import TERMO, CJSGComum


def _paginas_das_tabelas(brutos: list | str) -> list[int]:
    """Páginas de acórdãos e de monocráticas da busca: o portal não publica o total de resultados."""
    assert isinstance(brutos, list)
    return [n for _, n in _datatables_with_pages(brutos[0], parse_html(brutos[0]))]


@pytest.mark.integration
class TestCJSGTJRR(CJSGComum):
    """Tests for cjsg of TJRR."""

    raspador = TJRRScraper
    colunas_minimas = ("processo", "ementa", "relator")

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """Pagination brings *new* results from page 2, not a re-fetch of page 1.

        Asserting *new* processos (not just a larger count) pins the cursor
        actually advancing — a plain ``len(df_p2) > len(df_p1)`` passes even
        when page 2 merely repeats page 1's rows. This was the issue #287
        layer-2 bug (the backend ignored ``_first`` when the AJAX POST omitted
        the full results-form context); now fixed in ``_paginate``.
        """
        super().test_paginacao(pagina_1, paginas_1_e_2)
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

    @pytest.mark.usefixtures("pagina_1")
    def test_segunda_busca_na_mesma_instancia_respeita_os_filtros(self, scraper: TJRRScraper):
        """A segunda busca não devolve os resultados da primeira.

        Com o ``JSESSIONID`` da busca anterior, o portal ignorava a busca nova
        e repetia os resultados antigos, sem aviso. A instância da classe já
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

    def test_filtro_relator_traz_so_o_relator(self, scraper: TJRRScraper):
        """O relator vale só com o AJAX do checkbox; sem ele, vinham 3 de 20 linhas dele (17/12/2026)."""
        df = scraper.cjsg(
            "dano moral",
            relator=["ALMIRO PADILHA"],
            data_julgamento_inicio="01/01/2025",
            data_julgamento_fim="30/06/2025",
            paginas=1,
        )
        assert len(df) > 0
        assert set(df["relator"]) == {"ALMIRO PADILHA"}

    def test_filtro_orgao_julgador(self, scraper: TJRRScraper, brutos: list) -> None:
        """Conferido na auditoria de 17/12/2026 (#1127): 26/10 páginas de 54/13, e 20 de 20 linhas da Câmara Cível.

        O portal não dá o total de resultados, só o de páginas de cada tabela (acórdãos e monocráticas), e a
        conta é por ele. Em 18/12/2026, "direito" sem filtro tinha 7.006 páginas de acórdãos e 3.464 de
        monocráticas; com a Câmara Cível, 1.877 e 1.446, e as 20 linhas da página 1 eram dela.
        """
        com = scraper.cjsg_download(TERMO, paginas=1, orgao_julgador=["CAMARA_CIVEL"])
        sem_paginas = _paginas_das_tabelas(brutos)
        com_paginas = _paginas_das_tabelas(com)
        assert len(com_paginas) == len(sem_paginas) == 2
        assert all(0 < c < s for c, s in zip(com_paginas, sem_paginas, strict=True))
        assert set(scraper.cjsg_parse(com)["orgao_julgador"]) == {"Câmara Cível"}
