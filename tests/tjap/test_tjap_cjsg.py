"""Integration tests for the TJAP scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. Cada teste com filtro ou
``paginas`` próprio faz a sua.
"""
import pytest

from juscraper.courts.tjap.client import TJAPScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
@pytest.mark.xfail(
    reason="TJAP exige CAPTCHA Cloudflare Turnstile desde ~2026 — cjsg bloqueado "
    "via API pública (ref #279). Mantido como xfail não-strict: se o tribunal "
    "remover o Turnstile, o XPASS sinaliza que a coleta voltou a funcionar.",
    strict=False,
)
class TestCJSGTJAP(CJSGComum[TJAPScraper]):
    """Tests for cjsg of TJAP."""

    sigla = "tjap"
    colunas_minimas = ("processo", "ementa", "relator", "classe")
