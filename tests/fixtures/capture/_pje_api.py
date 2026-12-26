"""Helpers de captura comuns aos tribunais da família :mod:`juscraper.courts._pje_api`.

Usados por ``tests/fixtures/capture/trf1.py`` e ``trf3.py``, que chamam
:func:`capturar_endpoint` com os cenários de cada endpoint. Cada requisição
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

from juscraper.courts._pje_api.download import (
    PROCESSOS_PATH,
    AplicacaoPJe,
    baixar_documento,
    baixar_processo,
    buscar_processo,
)

from ._pseudonimizar import lote_pseudonimizado
from ._util import dump

#: Os samples têm páginas de 15 itens, o tamanho que a API usa sem ``size``: o cenário ``paginado`` tem várias.
TAMANHO_DA_PAGINA = 15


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
        if "size" in (kwargs.get("params") or {}):
            kwargs["params"] = {**kwargs["params"], "size": TAMANHO_DA_PAGINA}
        # A captura passa pelo retry do próprio raspador, que não é público.
        resp: requests.Response = scraper._request_with_retry(method, url, **kwargs)  # noqa: SLF001 - ver acima
        nome = nome_arquivo(cenario, url, kwargs.get("params"))
        corpo = json.dumps(resp.json(), ensure_ascii=False, indent=1) + "\n"
        dump(dest / nome, corpo.encode("utf-8"))
        logger.info("  %s", nome)
        time.sleep(0.5)
        return resp

    return request_fn


def capturar_endpoint(
    scraper: Any,
    app: AplicacaoPJe,
    cenarios: list[tuple[str, str]],
    dest: Path,
    logger: logging.Logger,
) -> dict[str, Any]:
    """Captura os cenários de um endpoint em ``dest`` e devolve os brutos de cada um.

    ``cenarios`` traz ``(nome do cenário, CNJ formatado)``. O cenário
    ``sem_resultado`` grava só a busca, que precisa vir vazia; os demais
    precisam ser achados. Os JSON antigos de ``dest`` são apagados antes.

    Raises:
        RuntimeError: Cenário ``sem_resultado`` com resultado, ou outro
            cenário sem resultado.
    """
    dest.mkdir(parents=True, exist_ok=True)
    for antigo in dest.glob("*.json*"):
        antigo.unlink()
    tag = f"[{app.tribunal.lower()}] {dest.name}"
    brutos: dict[str, Any] = {}
    for cenario, cnj in cenarios:
        logger.info("%s/%s: %s", tag, cenario, cnj)
        request_fn = gravador(scraper, cenario, dest, logger)
        if cenario == "sem_resultado":
            if buscar_processo(request_fn, app, cnj)["result"]:
                raise RuntimeError(f"{tag}: {cnj} deveria não ter resultado")
            continue
        # Os polos, a busca e as movimentações do cenário citam os mesmos nomes.
        with lote_pseudonimizado():
            bruto = baixar_processo(request_fn, app, cnj)
        if bruto is None:
            raise RuntimeError(f"{tag}: {cnj} sem resultado; escolha outro CNJ")
        brutos[cenario] = bruto
        for recurso in ("movimentacoes", "documentos", "poloAtivo", "poloPassivo"):
            info = bruto[recurso][0]["pageInfo"] if bruto[recurso] else "falhou"
            logger.info("%s   %s: %s", tag, recurso, info)
    return brutos


def capturar_peca(
    scraper: Any, app: AplicacaoPJe, bruto: dict[str, Any], destino: Path, logger: logging.Logger
) -> None:
    """Grava em ``destino`` o PDF do primeiro documento do processo ``bruto``."""
    id_documento = bruto["documentos"][0]["result"][0]["id"]
    # Passa pelo retry do próprio raspador, que não é público.
    pdf = baixar_documento(scraper._request_with_retry, app, id_documento, bruto["busca"]["idProcesso"])  # noqa: SLF001 - ver acima
    dump(destino, pdf)  # grava o PDF fictício, com o cabeçalho do original
    logger.info("[%s] %s (%d bytes)", app.tribunal.lower(), destino.relative_to(destino.parents[1]), len(pdf))
