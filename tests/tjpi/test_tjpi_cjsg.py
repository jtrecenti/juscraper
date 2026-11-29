"""Integration tests for the TJPI scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pytest

from juscraper.courts.tjpi.client import TJPIScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPI(CJSGComum[TJPIScraper]):
    """Tests for cjsg of TJPI."""

    sigla = "tjpi"
    colunas_minimas = ("processo", "ementa")
