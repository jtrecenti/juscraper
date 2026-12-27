"""O catálogo dos dados abertos do STJ (CKAN): que arquivos de espelhos cada órgão tem agora."""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

import requests

from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.utils.cache_de_arquivos import ArquivoRemoto

BASE_URL = "https://dadosabertos.web.stj.jus.br"
CATALOGO_URL = f"{BASE_URL}/api/3/action/package_show"

_EXTENSOES = (".json", ".zip")  # o .csv é o dicionário de dados


def conjunto_do_orgao(orgao: str) -> str:
    """O conjunto de dados dos espelhos do ``orgao`` (``"terceira-turma"``)."""
    return f"espelhos-de-acordaos-{orgao}"


def _arquivo(recurso: dict[str, Any]) -> ArquivoRemoto | None:
    """O arquivo de um recurso do catálogo; ``None`` no que não é de espelhos.

    O nome sai da URL, porque ``name`` vem vazio em alguns recursos, e leva o
    começo do id, porque o portal publica dois arquivos com o mesmo nome (a
    Quinta Turma tem dois ``20241130.json``).
    """
    url = recurso.get("url") or ""
    nome = PurePosixPath(urlsplit(url).path)
    if nome.suffix.lower() not in _EXTENSOES or not url.startswith(f"{BASE_URL}/"):
        return None
    if not (versao := recurso["last_modified"] or recurso["created"]):
        raise KeyError("last_modified")
    return ArquivoRemoto(
        nome=f"{nome.stem}_{recurso['id'][:8]}{nome.suffix.lower()}",
        url=url,
        tamanho=int(recurso["size"]),
        versao=versao,
    )


def arquivos_do_catalogo(resposta: requests.Response) -> list[ArquivoRemoto]:
    """Os arquivos de espelhos da resposta do ``package_show``.

    Raises:
        InvalidJSONResponseError: Corpo que não é um objeto JSON.
        PaginaInesperadaError: Catálogo sem nenhum arquivo de espelhos, ou com arquivo sem tamanho ou data.
    """
    corpo = exigir_json(resposta, dict)
    try:
        arquivos = [arquivo for recurso in corpo["result"]["resources"] if (arquivo := _arquivo(recurso))]
    except (KeyError, TypeError) as exc:
        raise _inesperado(resposta, f"fora do formato esperado ({type(exc).__name__}: {exc})") from exc
    if not arquivos:
        raise _inesperado(resposta, "sem nenhum arquivo de espelhos")
    return arquivos


def _inesperado(resposta: requests.Response, problema: str) -> PaginaInesperadaError:
    return PaginaInesperadaError(
        f"STJ: o catálogo dos dados abertos veio {problema}. Para buscar no que já está no cache, passe "
        "atualizar=False.",
        tribunal="STJ", etapa="catálogo", url=resposta.url,
    )
