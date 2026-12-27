"""Adaptador TLS do TJCE (``SECLEVEL=1``), carregado só quando a sessão HTTP é criada."""
from __future__ import annotations

import ssl

from urllib3.util.ssl_ import create_urllib3_context

from ...core.tls import ContextoTLSAdapter


class _TJCETLSAdapter(ContextoTLSAdapter):
    """TJCE requires TLS SECLEVEL=1 due to its server configuration."""

    def contexto_ssl(self) -> ssl.SSLContext:
        """Contexto com ``SECLEVEL=1``."""
        ctx = create_urllib3_context()
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
        return ctx


def adaptador_tls_tjce() -> ContextoTLSAdapter:
    """Cria o adaptador TLS do TJCE."""
    return _TJCETLSAdapter()
