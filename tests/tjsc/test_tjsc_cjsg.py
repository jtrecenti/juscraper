"""Integration tests for the TJSC scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pytest

from juscraper.courts.tjsc.client import TJSCScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJSC(CJSGComum[TJSCScraper]):
    """Tests for cjsg of TJSC."""

    sigla = "tjsc"
    colunas_minimas = ("processo", "ementa", "relator")
