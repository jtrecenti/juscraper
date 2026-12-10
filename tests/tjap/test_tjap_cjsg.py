"""Integration tests for the TJAP scraper."""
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
class TestCJSGTJAP(CJSGComum):
    """Tests for cjsg of TJAP."""

    raspador = TJAPScraper
    colunas_minimas = ("processo", "ementa", "relator", "classe")
