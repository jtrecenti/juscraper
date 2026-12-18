"""Integration tests for the TJRO scraper.

O firewall do TJRO bloqueia por alguns minutos o IP que faz muitos pedidos
seguidos. O marker ``anti_bot`` converte esse bloqueio, que depende do IP e do
que ele pediu antes, em xfail; qualquer outra falha continua vermelha.
"""
import pytest

from juscraper.courts.tjro.client import TJROScraper
from juscraper.utils.cnj import clean_cnj
from tests._cjsg_integracao import CJSGComum

pytestmark = pytest.mark.anti_bot


@pytest.mark.integration
class TestCJSGTJRO(CJSGComum):
    """Tests for cjsg of TJRO."""

    raspador = TJROScraper
    colunas_minimas = ("processo", "ementa", "relator")

    def test_filtro_numero_processo_com_mascara(self, scraper: TJROScraper) -> None:
        """O número com a máscara traz o processo (o índice guarda só os dígitos; antes, 0 resultados)."""
        df = scraper.cjsg("dano moral", numero_processo="7003840-67.2024.8.22.0001", paginas=1)
        assert len(df) > 0
        assert {clean_cnj(p) for p in df["processo"]} == {"70038406720248220001"}
