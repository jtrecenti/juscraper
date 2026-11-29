"""Integration tests for the TJMS CJSG scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjms.client import TJMSScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJMS(CJSGComumEsaj[TJMSScraper]):
    """Tests for TJMS cjsg (jurisprudence)."""

    sigla = "tjms"
    colunas_minimas = ("ementa", "processo")

    def test_filtro_data(self, scraper: TJMSScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="01/01/2024",
            data_julgamento_fim="30/06/2024",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_baixar_acordaos_da_primeira_linha_do_cjsg(self, tmp_path, pagina_1):
        """O ``cd_acordao`` do cjsg leva ao PDF do acórdão, sem login nem captcha (#466).

        A linha vem da busca da classe; o PDF, de uma instância nova, sem a
        sessão da busca, que grava no ``download_path``.
        """
        scraper = jus.scraper("tjms", download_path=str(tmp_path))
        df = pagina_1.head(1)
        resultado = scraper.baixar_acordaos(df)
        assert resultado["motivo_falha"].tolist() == [None]
        caminho = Path(resultado["caminho_acordao"].iloc[0])
        assert caminho.name == f"{df['cd_acordao'].iloc[0]}.pdf"
        assert caminho.read_bytes().startswith(b"%PDF")
