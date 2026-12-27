"""Definição leve de instalação do PJe pela API JSON ``/v1`` (TRF1 e TRF3).

Separada de :mod:`.download` para os clientes declararem ``APLICACAO_1G`` e
``APLICACAO_2G`` sem carregar ``requests`` nem ``urllib3`` na criação.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass


@dataclass(frozen=True)
class AplicacaoPJe:
    """Uma instalação da consulta pública: sigla do tribunal e raízes da API e da tela."""

    #: Sigla usada nas mensagens de erro e no logger (``juscraper.<sigla>``).
    tribunal: str
    #: Raiz sob a qual ficam as rotas ``/v1/...``, sem barra no fim.
    api_url: str
    #: Raiz da tela que vai no cabeçalho ``x-pagina-origem`` (TRF3); ``None`` sem o cabeçalho (TRF1).
    origem_url: str | None = None
    #: Se a API só responde a TLS de navegador (extra ``juscraper[tls]``).
    tls_navegador: bool = False

    @property
    def logger(self) -> logging.Logger:
        """Logger do tribunal, ``juscraper.<sigla em minúsculas>``."""
        return logging.getLogger(f"juscraper.{self.tribunal.lower()}")
