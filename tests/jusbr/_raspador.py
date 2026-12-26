"""Raspador autenticado, endereços e processos neutros dos contratos offline do JusBR."""
from __future__ import annotations

from typing import Any

import juscraper as jus
from tests._helpers import jwt_de_teste

API_URL = "https://portaldeservicos.pdpj.jus.br/api/v2/processos"
LIST_URL = f"{API_URL}/"
TEXT_URL = "https://api-processo.data-lake.pdpj.jus.br/processo-api/api/v1/processos"

# Os CNJs neutros que ``tests/fixtures/capture/jusbr.py`` põe no lugar dos reais.
CNJ_1 = "00000000000000000000"
CNJ_2 = "11111111111111111111"
CNJ_1_FORMATADO = "0000000-00.0000.0.00.0000"
CNJ_2_FORMATADO = "1111111-11.1111.1.11.1111"
# O corpo do 404 da listagem ao CNJ inexistente, medido por @jtrecenti em 24 e 25/12/2026 (#1030, #1393).
PROCESSO_INEXISTENTE = {
    "status": 404,
    "error": "Not Found",
    "message": "Processo informado não existe no ambiente consultado.",
    "code": "RECURSO_NAO_ENCONTRADO",
}
UUID_TEXT_1 = "11111111-1111-1111-1111-111111111111"
UUID_BIN_1 = "22222222-2222-2222-2222-222222222222"
UUID_TEXT_2 = "33333333-3333-3333-3333-333333333333"


def raspador_autenticado(**kwargs: Any):
    """O raspador do JusBR com um JWT de teste válido e ``sleep_time=0``, salvo outro em ``kwargs``."""
    raspador = jus.scraper("jusbr", **{"sleep_time": 0.0, **kwargs})
    raspador.auth(jwt_de_teste())
    return raspador
