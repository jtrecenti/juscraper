"""Integration tests for the TJPB scraper."""
import pytest

from juscraper.courts.tjpb.client import TJPBScraper
from tests._cjsg_integracao import CJSGComum

PROCESSO = "0815435-18.2022.8.15.0001"
"""Processo com acórdão na busca por "dano moral" (conferido em 17/12/2026)."""


@pytest.mark.integration
class TestCJSGTJPB(CJSGComum):
    """Tests for cjsg of TJPB."""

    raspador = TJPBScraper
    colunas_minimas = ("processo", "ementa")

    def test_filtro_numero_processo(self, scraper: TJPBScraper) -> None:
        """A busca com ``numero_processo`` traz só esse processo.

        Com o campo errado (``nr_rocesso``), o servidor ignorava o filtro e a
        página 1 vinha com 10 processos quaisquer.
        """
        df = scraper.cjsg("dano moral", numero_processo=PROCESSO, paginas=1)
        assert set(df["processo"]) == {PROCESSO}
