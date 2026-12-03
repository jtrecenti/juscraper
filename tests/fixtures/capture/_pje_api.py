"""Helpers de captura comuns aos tribunais da família :mod:`juscraper.courts._pje_api`.

Usados por ``tests/fixtures/capture/trf1.py`` e ``trf3.py``. Cada requisição
passa pelos helpers de produção com um ``request_fn`` que grava a resposta
crua num arquivo com o nome que :mod:`tests._pje_api` lê:

* ``<cenario>_busca.json``: envelope de ``/v1/processos?numeroProcesso=...``;
* ``<cenario>_dados.json``: envelope de ``/v1/processos/<id>/dados``;
* ``<cenario>_<recurso>_page_<n>.json``: página ``n`` (0-based, o valor do
  parâmetro ``page``) de cada recurso paginado.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests

from juscraper.courts._pje_api.download import PROCESSOS_PATH


def nome_arquivo(cenario: str, url: str, params: dict[str, Any] | None) -> str:
    """Deriva o nome do sample a partir da rota pedida."""
    caminho = url.split(PROCESSOS_PATH, 1)[1].strip("/")
    if not caminho:
        return f"{cenario}_busca.json"
    recurso = caminho.split("/")[-1]
    if params and "page" in params:
        return f"{cenario}_{recurso}_page_{params['page']}.json"
    return f"{cenario}_{recurso}.json"


def gravador(scraper: Any, cenario: str, dest: Path, logger: logging.Logger) -> Callable[..., requests.Response]:
    """``request_fn`` que delega ao retry do scraper e grava a resposta JSON."""

    def request_fn(method: str, url: str, **kwargs: Any) -> requests.Response:
        # A captura passa pelo retry do próprio raspador, que não é público.
        resp: requests.Response = scraper._request_with_retry(method, url, **kwargs)  # noqa: SLF001
        nome = nome_arquivo(cenario, url, kwargs.get("params"))
        corpo = json.dumps(resp.json(), ensure_ascii=False, indent=1) + "\n"
        (dest / nome).write_text(corpo, encoding="utf-8")
        logger.info("  %s", nome)
        time.sleep(0.5)
        return resp

    return request_fn
