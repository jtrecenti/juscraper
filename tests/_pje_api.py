"""Registra no ``responses`` as respostas capturadas da API JSON da consulta pública do PJe.

Comum aos tribunais da família :mod:`juscraper.courts._pje_api` (TRF1 e
TRF3). Os samples ficam numa pasta por endpoint, com os nomes que
``tests/fixtures/capture/_pje_api.py`` grava (``<cenario>_busca.json``,
``<cenario>_dados.json``, ``<cenario>_<recurso>_page_<n>.json``). Cada
cenário é registrado com matchers de query string e do cabeçalho
``x-pagina-origem`` (presente com o valor esperado quando a aplicação declara
``origem_url``, ausente quando não declara), então uma requisição fora do
roteiro esperado cai sem mock e vira ``ConnectionError``.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import responses
from responses import matchers

from juscraper.courts._pje_api.download import (
    ITENS_POR_PAGINA,
    RECURSOS_PAGINADOS,
    AplicacaoPJe,
    busca_url,
    recurso_url,
)
from tests._samples import ler_sample, samples_em


def carregar(pasta: Path, nome: str) -> dict[str, Any]:
    """Lê um sample JSON da pasta do endpoint."""
    resultado: dict[str, Any] = json.loads(ler_sample(pasta / nome))
    return resultado


def primeiro_resultado(pasta: Path, cenario: str) -> dict[str, Any]:
    """Primeiro item da busca do cenário (``numeroProcesso``, ``idProcesso``...)."""
    item: dict[str, Any] = carregar(pasta, f"{cenario}_busca.json")["result"][0]
    return item


def paginas_do_recurso(pasta: Path, cenario: str, recurso: str) -> list[Path]:
    """Arquivos de página do recurso, em ordem numérica de ``page``."""
    return sorted(samples_em(pasta, f"{cenario}_{recurso}_page_*.json"), key=lambda p: int(p.stem.rsplit("_", 1)[1]))


def envelopes_do_recurso(pasta: Path, cenario: str, recurso: str) -> list[dict[str, Any]]:
    """Os envelopes de todas as páginas de um recurso do cenário, na ordem da API."""
    return [json.loads(ler_sample(a)) for a in paginas_do_recurso(pasta, cenario, recurso)]


def bruto_do_cenario(pasta: Path, cenario: str) -> dict[str, Any]:
    """O bruto que o download montaria para o cenário: busca, ``/dados`` e as páginas de cada recurso."""
    bruto: dict[str, Any] = {
        "busca": primeiro_resultado(pasta, cenario),
        "dados": carregar(pasta, f"{cenario}_dados.json"),
    }
    for recurso in RECURSOS_PAGINADOS:
        bruto[recurso] = envelopes_do_recurso(pasta, cenario, recurso)
    return bruto


def itens_do_cenario(pasta: Path, cenario: str, recurso: str) -> list[dict[str, Any]]:
    """Concatena o ``result`` de todas as páginas de um recurso do cenário."""
    return [item for envelope in envelopes_do_recurso(pasta, cenario, recurso) for item in envelope["result"]]


def matcher_de_origem(app: AplicacaoPJe, rota: str) -> Callable[..., tuple[bool, str]]:
    """Confere o ``x-pagina-origem`` da rota, ou a ausência dele sem ``origem_url``."""
    if app.origem_url is not None:
        return matchers.header_matcher({"x-pagina-origem": f"{app.origem_url}{rota}"})

    def sem_origem(request) -> tuple[bool, str]:
        if "x-pagina-origem" in request.headers:
            return False, f"x-pagina-origem não deveria ir ao {app.tribunal}"
        return True, ""

    return sem_origem


def registrar_busca(app: AplicacaoPJe, pasta: Path, cenario: str, numero_processo: str) -> None:
    """Registra a busca do cenário, conferindo ``page=0``, o número e a origem."""
    responses.add(
        responses.GET,
        busca_url(app.api_url),
        json=carregar(pasta, f"{cenario}_busca.json"),
        match=[
            matchers.query_param_matcher({"page": "0", "numeroProcesso": numero_processo}),
            matcher_de_origem(app, "/"),
        ],
    )


def registrar_dados(app: AplicacaoPJe, pasta: Path, cenario: str) -> None:
    """Registra a busca e o ``/dados`` do cenário, os dois pedidos do ``vinculos`` em cada grau."""
    item = primeiro_resultado(pasta, cenario)
    registrar_busca(app, pasta, cenario, item["numeroProcesso"])
    responses.add(
        responses.GET,
        recurso_url(app.api_url, item["idProcesso"], "dados"),
        json=carregar(pasta, f"{cenario}_dados.json"),
        match=[matcher_de_origem(app, f"/processo/{item['idProcesso']}")],
    )


def registrar_processo(
    app: AplicacaoPJe,
    pasta: Path,
    cenario: str,
    *,
    status_recursos_sem_sample: int = 500,
    substituir: Mapping[str, list[dict[str, Any]]] | None = None,
) -> int:
    """Registra busca, ``/dados`` e todas as páginas de cada recurso do cenário.

    Recurso sem sample (o ``poloPassivo`` que a API do TRF3 responde com 500)
    recebe ``status_recursos_sem_sample``. ``substituir`` troca as páginas de
    um recurso por envelopes montados no teste (``{recurso: [page_0,
    page_1]}``). Devolve o número de páginas registradas, para o teste
    conferir que nenhuma sobrou.
    """
    id_processo = primeiro_resultado(pasta, cenario)["idProcesso"]
    origem = matcher_de_origem(app, f"/processo/{id_processo}")
    registrar_dados(app, pasta, cenario)
    paginas = 0
    substituir = substituir or {}
    for recurso in RECURSOS_PAGINADOS:
        url = recurso_url(app.api_url, id_processo, recurso)
        envelopes: list[tuple[int, dict[str, Any]]]
        if recurso in substituir:
            envelopes = list(enumerate(substituir[recurso]))
        else:
            envelopes = [
                (int(arquivo.stem.rsplit("_", 1)[1]), json.loads(ler_sample(arquivo)))
                for arquivo in paginas_do_recurso(pasta, cenario, recurso)
            ]
        if not envelopes:
            responses.add(
                responses.GET,
                url,
                json={"status": status_recursos_sem_sample, "error": "Internal Server Error"},
                status=status_recursos_sem_sample,
            )
            continue
        for page, envelope in envelopes:
            responses.add(
                responses.GET,
                url,
                json=envelope,
                match=[matchers.query_param_matcher({"page": str(page), "size": str(ITENS_POR_PAGINA)}), origem],
            )
            paginas += 1
    return paginas
