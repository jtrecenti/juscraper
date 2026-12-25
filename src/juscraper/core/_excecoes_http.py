"""Exceções HTTP que herdam de classes do ``requests``, carregadas só sob demanda.

Reexportadas por :mod:`juscraper.core.exceptions` via ``__getattr__`` para que
criar um raspador não carregue o ``requests`` nem o ``urllib3``.
"""
from __future__ import annotations

import requests

from juscraper.core.exceptions import FalhaDeAutenticacaoError


class CredencialRecusadaError(requests.HTTPError, FalhaDeAutenticacaoError):
    """HTTP 401 da credencial de quem usa a biblioteca: a chave do DataJud, o token da PDPJ e do JusBR.

    É ``requests.HTTPError``, com a mesma resposta, e propaga em todo laço. O
    401 dos demais raspadores (sessão aberta pelo portal) vira falha da linha.
    """

    interrupcao = "do 401"


class PrazoTotalEsgotadoError(requests.Timeout):
    """O pedido HTTP passou do prazo total (``juscraper.core.sessao.prazo_total``), embora cada leitura viesse a tempo.

    É ``requests.Timeout`` e é tratado como qualquer timeout.
    """
