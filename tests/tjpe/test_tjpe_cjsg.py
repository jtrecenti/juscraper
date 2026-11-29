"""Integration tests for the TJPE scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pandas as pd
import pytest

from juscraper.courts.tjpe.client import TJPEScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPE(CJSGComum[TJPEScraper]):
    """Tests for cjsg of TJPE."""

    sigla = "tjpe"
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
