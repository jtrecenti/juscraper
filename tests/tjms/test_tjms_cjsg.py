"""Integration tests for the TJMS CJSG scraper."""
from pathlib import Path

import pytest

import juscraper as jus
from juscraper.courts.tjms.client import TJMSScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJMS(CJSGComumEsaj):
    """Tests for TJMS cjsg (jurisprudence)."""

    raspador = TJMSScraper
    colunas_minimas = ("ementa", "processo")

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

    def test_baixar_acordao_pelos_codigos_da_primeira_linha(self, tmp_path, pagina_1):
        """O ``baixar_acordao`` com o ``cd_acordao`` e o ``cd_foro`` da linha grava o PDF em ``diretorio``."""
        linha = pagina_1.iloc[0]
        caminho = Path(TJMSScraper().baixar_acordao(linha.cd_acordao, linha.cd_foro, diretorio=str(tmp_path)))
        assert caminho.read_bytes().startswith(b"%PDF")
