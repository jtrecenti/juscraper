"""Liga os helpers de :mod:`tests._pje_api` aos samples e às aplicações do TRF3.

Os samples ficam em ``tests/trf3/samples/<endpoint>/``, gravados por
``tests/fixtures/capture/trf3.py``. A aplicação do TRF3 manda o cabeçalho
``x-pagina-origem``; os matchers conferem o valor dele em cada rota.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from juscraper.courts._pje_api.download import RECURSOS_PAGINADOS
from juscraper.courts.trf3.download import APLICACAO_1G, APLICACAO_2G
from tests import _pje_api

SAMPLES = Path(__file__).parent / "samples"
_APLICACOES = {app.api_url: app for app in (APLICACAO_1G, APLICACAO_2G)}


def carregar(endpoint: str, nome: str) -> dict[str, Any]:
    """Lê um sample JSON do endpoint."""
    return _pje_api.carregar(SAMPLES / endpoint, nome)


def numero_do_cenario(endpoint: str, cenario: str) -> str:
    """Número de processo (com máscara) de um cenário com resultado."""
    numero: str = _pje_api.primeiro_resultado(SAMPLES / endpoint, cenario)["numeroProcesso"]
    return numero


def id_processo_do_cenario(endpoint: str, cenario: str) -> str:
    """Token ``idProcesso`` do cenário, que compõe as URLs do detalhe."""
    id_processo: str = _pje_api.primeiro_resultado(SAMPLES / endpoint, cenario)["idProcesso"]
    return id_processo


def paginas_do_cenario(endpoint: str, cenario: str, recurso: str) -> list[dict[str, Any]]:
    """Os envelopes de todas as páginas de um recurso do cenário, na ordem da API."""
    return _pje_api.envelopes_do_recurso(SAMPLES / endpoint, cenario, recurso)


def bruto_do_cenario(cenario: str, endpoint: str = "cpopg") -> dict[str, Any]:
    """O bruto que o download montaria para o cenário: busca, ``/dados`` e as páginas de cada recurso."""
    bruto: dict[str, Any] = {
        "busca": carregar(endpoint, f"{cenario}_busca.json")["result"][0],
        "dados": carregar(endpoint, f"{cenario}_dados.json"),
    }
    for recurso in RECURSOS_PAGINADOS:
        bruto[recurso] = paginas_do_cenario(endpoint, cenario, recurso)
    return bruto


def registrar_busca(base_url: str, endpoint: str, cenario: str, numero_processo: str) -> None:
    """Registra a busca do cenário, conferindo ``page=0``, o número e a origem."""
    _pje_api.registrar_busca(_APLICACOES[base_url], SAMPLES / endpoint, cenario, numero_processo)


def registrar_processo(
    base_url: str,
    endpoint: str,
    cenario: str,
    *,
    status_recursos_sem_sample: int = 500,
    substituir: Mapping[str, list[dict[str, Any]]] | None = None,
) -> int:
    """Registra busca, ``/dados`` e as páginas do cenário (ver :func:`tests._pje_api.registrar_processo`)."""
    return _pje_api.registrar_processo(
        _APLICACOES[base_url],
        SAMPLES / endpoint,
        cenario,
        status_recursos_sem_sample=status_recursos_sem_sample,
        substituir=substituir,
    )


def itens_do_cenario(endpoint: str, cenario: str, recurso: str) -> list[dict[str, Any]]:
    """Concatena o ``result`` de todas as páginas de um recurso do cenário."""
    return _pje_api.itens_do_cenario(SAMPLES / endpoint, cenario, recurso)


def envelope_paginado(itens: list[dict[str, Any]], tamanho: int = 15) -> list[dict[str, Any]]:
    """Reparte ``itens`` em envelopes de página no formato da API.

    ``pageInfo.current`` e ``pageInfo.last`` são 1-based, como nas respostas
    reais; ``tamanho`` é o ``size`` que a API usa para documentos (15).
    """
    blocos = [itens[i : i + tamanho] for i in range(0, len(itens), tamanho)] or [[]]
    return [
        {
            "status": "ok",
            "code": "200",
            "messages": [],
            "result": bloco,
            "pageInfo": {"current": n + 1, "last": len(blocos), "size": tamanho, "count": len(itens)},
        }
        for n, bloco in enumerate(blocos)
    ]


def documentos_em_duas_paginas() -> list[dict[str, Any]]:
    """Documentos reais de dois processos (13 + 8) repartidos em 2 páginas de 15.

    Nenhum processo capturado tem mais de 15 documentos; a fixture junta os
    itens reais do ``normal`` do 1º e do 2º grau para exercitar a segunda
    página do recurso ``documentos``.
    """
    itens = itens_do_cenario("cpopg", "normal", "documentos") + itens_do_cenario("cposg", "normal", "documentos")
    return envelope_paginado(itens)
