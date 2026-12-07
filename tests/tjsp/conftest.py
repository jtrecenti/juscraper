"""Fixtures compartilhadas pelos testes do TJSP."""
import pytest

import juscraper
from juscraper.courts.tjsp.client import TJSPScraper


@pytest.fixture(scope="module")
def tjsp() -> TJSPScraper:
    """Uma instância por módulo, para os testes de integração reaproveitarem a sessão e as buscas."""
    return juscraper.scraper('tjsp')
