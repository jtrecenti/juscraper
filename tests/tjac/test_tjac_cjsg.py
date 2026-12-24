"""Integration tests for the TJAC CJSG scraper."""
from unittest.mock import MagicMock

import pytest

import juscraper as jus
from juscraper.courts.tjac.client import TJACScraper
from tests._cjsg_integracao import CJSGComumEsaj


@pytest.mark.integration
class TestCJSGTJAC(CJSGComumEsaj):
    """Tests for TJAC cjsg (jurisprudence)."""

    raspador = TJACScraper
    colunas_minimas = ("ementa", "processo")
    comarcas = ((2, "Cruzeiro do Sul"), (14, "Tarauacá"))
    relatores = (("2218", "Des. Elcio Mendes"), ("2132", "Desª. Waldirene Cordeiro"))
    juiz_prolator = ("1052", "Juiz de Direito Cloves Augusto Alves Cabral Ferreira")
    assuntos = (("11806", "Empréstimo consignado"), ("6226", "Inclusão Indevida em Cadastro de Inadimplentes"))
    orgaos = (("0-1", "Primeira Câmara Cível"), ("0-29", "Segunda Câmara Cível"))


class TestCJSGTJACDateRangeValidation:
    """Pre-request date-range validation (#91). Unit-level, no network."""

    def _make_scraper(self):
        scraper = jus.scraper("tjac")
        scraper.session = MagicMock()
        return scraper

    def test_julgamento_over_limit_raises_before_request(self):
        scraper = self._make_scraper()
        with pytest.raises(ValueError, match="data_julgamento"):
            scraper.cjsg_download(
                pesquisa="direito",
                data_julgamento_inicio="01/01/2020",
                data_julgamento_fim="31/12/2021",
            )
        scraper.session.get.assert_not_called()
        scraper.session.post.assert_not_called()

    def test_publicacao_over_limit_raises_before_request(self):
        scraper = self._make_scraper()
        with pytest.raises(ValueError, match="data_publicacao"):
            scraper.cjsg_download(
                pesquisa="direito",
                data_publicacao_inicio="01/01/2020",
                data_publicacao_fim="31/12/2021",
            )
        scraper.session.get.assert_not_called()
        scraper.session.post.assert_not_called()
