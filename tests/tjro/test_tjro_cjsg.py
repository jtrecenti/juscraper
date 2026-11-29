"""Integration tests for the TJRO scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pytest

from juscraper.courts.tjro.client import TJROScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJRO(CJSGComum[TJROScraper]):
    """Tests for cjsg of TJRO."""

    sigla = "tjro"
    colunas_minimas = ("processo", "ementa", "relator")
