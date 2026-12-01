"""Integration tests for the TJPE scraper."""
import pandas as pd
import pytest

from juscraper.courts.tjpe.client import TJPEScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPE(CJSGComum):
    """Tests for cjsg of TJPE."""

    raspador = TJPEScraper
    colunas_minimas = ("processo", "relator", "ementa", "data_julgamento")

    def test_monocraticas_tem_coluna_ementa(self, scraper: TJPEScraper):
        """Monocráticas saem com a coluna ``ementa``, ausente (o bloco não tem ementa).

        "dano moral" tem monocráticas. Se este teste cai no ``UserWarning`` de
        "Nenhum documento encontrado" e os de acórdãos passam, a pesquisa de
        monocráticas está fora do ar no portal (madrugada de 29/11/2026):
        confira no portal e rode de novo.
        """
        df = scraper.cjsg("dano moral", paginas=1, tipo_decisao="monocraticas")
        assert len(df) > 0
        assert df["ementa"].map(pd.isna).all()
