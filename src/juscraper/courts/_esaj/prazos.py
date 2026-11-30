"""Prazo, tentativas e falhas passageiras dos pedidos do eSAJ feitos direto na ``requests.Session``.

Valem para o cpopg e o cposg do TJSP e para o cjpg do eSAJ (TJSP e TJMS), que
não passam pelo retry de :class:`~juscraper.core.http.HTTPScraper`. O cjsg do
eSAJ usa ``_request_with_retry``, com prazo próprio (ver :mod:`.download`).
"""

import requests

from ...core.http import RETRYABLE_STATUSES

# Pedidos por processo (cpopg e cposg) ou por página (cjpg) antes de desistir.
TENTATIVAS = 5

# (conexão, leitura), em segundos, de cada pedido. Sem prazo, uma conexão que
# o eSAJ deixa aberta sem responder prende o lote inteiro, e o laço de
# tentativas nunca roda. O prazo estourado vira requests.Timeout, que os laços
# de tentativas tratam (#484). A conexão curta faz o portal fora do ar falhar
# logo, sem 60 s por tentativa.
TIMEOUT = (10, 60)

_REDE_PASSAGEIRA: tuple[type[requests.RequestException], ...] = (
    requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError,
)


def falha_de_transporte_passageira(erro: BaseException) -> bool:
    """Diz se a falha de ``requests`` pode passar com novo pedido.

    Passam o status de :data:`~juscraper.core.http.RETRYABLE_STATUSES` (o 403
    intermitente do WAF do eSAJ, o 429 e os 5xx), a conexão que não abre ou
    cai no meio do corpo e o prazo estourado. O resto dá o mesmo resultado a
    cada pedido: os demais 4xx, o ``TooManyRedirects``, a URL inválida e o
    corpo que não descomprime.
    """
    if isinstance(erro, requests.HTTPError):
        return erro.response is not None and erro.response.status_code in RETRYABLE_STATUSES
    return isinstance(erro, _REDE_PASSAGEIRA)
