"""Integration tests for the TJBA scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pytest

from juscraper.courts.tjba.client import TJBAScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJBA(CJSGComum[TJBAScraper]):
    """Tests for TJBA cjsg."""

    sigla = "tjba"
    colunas_minimas = ("processo", "relator", "orgao_julgador", "ementa", "data_publicacao")

    def test_filtro_data(self, scraper: TJBAScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_publicacao_inicio="2024-01-01",
            data_publicacao_fim="2024-06-30",
            paginas=1,
        )
        assert len(df) > 0

    def test_numero_recurso(self, scraper: TJBAScraper, pagina_1):
        """A busca por número traz só as decisões do processo pedido.

        O número sai de uma busca ao vivo, porque um processo fixo pode sair
        da base do TJBA.
        """
        assert len(pagina_1) > 0, "a busca que fornece o número veio vazia"
        processo = pagina_1["processo"].iloc[0]
        assert isinstance(processo, str)
        assert processo

        df = scraper.cjsg("", numero_recurso=processo, paginas=1)
        assert len(df) >= 1
        assert (df["processo"] == processo).all()
