"""Integration tests for the TJPB scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pytest

from juscraper.courts.tjpb.client import TJPBScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPB(CJSGComum[TJPBScraper]):
    """Tests for cjsg of TJPB."""

    sigla = "tjpb"
    colunas_minimas = ("processo", "ementa")
