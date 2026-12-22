"""O que outros testes usam de ``test_extras_reais.py``, fora dele para não os acoplar."""

from __future__ import annotations

EXIGE_EXTRAS = "JUSCRAPER_EXIGE_EXTRAS"


#: Módulo que cada extra de usuário traz; ``tests/ci_workflows/`` confere que
#: a lista é a dos extras do ``pyproject.toml``, fora as ferramentas.
MODULO_DO_EXTRA = {
    "tls": "curl_cffi.requests",
    "navegador": "playwright.sync_api",
    "captcha": "txtcaptcha",
}
