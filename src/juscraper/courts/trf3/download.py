"""Instalações da consulta pública do PJe do TRF3 (API de :mod:`juscraper.courts._pje_api.download`).

As duas declaram ``tls_navegador`` porque o Akamai do portal deixa sem resposta
as requisições sem TLS de navegador.
"""
from __future__ import annotations

from .._pje_api.download import AplicacaoPJe

#: Sigla usada nas mensagens de erro e de log.
TRIBUNAL = "TRF3"

BASE_URL_1G = "https://pje1g-consultapublica.trf3.jus.br"
BASE_URL_2G = "https://pje2g-consultapublica.trf3.jus.br"

APLICACAO_1G = AplicacaoPJe(TRIBUNAL, BASE_URL_1G, origem_url=BASE_URL_1G, tls_navegador=True)
APLICACAO_2G = AplicacaoPJe(TRIBUNAL, BASE_URL_2G, origem_url=BASE_URL_2G, tls_navegador=True)
