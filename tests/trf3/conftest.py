"""Fixtures dos testes do TRF3."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _sem_tls_navegador_no_cjsg(monkeypatch, request):
    """Nos testes offline, o ``cjsg`` não monta o adapter de TLS e o ``responses`` intercepta.

    A consulta processual (família ``_pje_api``) é desligada pela fixture
    ``_sem_tls_navegador`` de ``tests/conftest.py``, que também define
    ``tls_real``.
    """
    if request.node.get_closest_marker("integration") is not None or "tls_real" in request.fixturenames:
        return
    monkeypatch.setattr("juscraper.courts.trf3.cjsg_download.montar_tls_navegador", lambda *_: None)
