"""A chave pública da API do DataJud recusada pelo CNJ (HTTP 401): o que dizer a quem usa a biblioteca."""
from __future__ import annotations

import requests

from ...core.parse_utils import corpo_json

#: Página do CNJ que publica a chave pública vigente da API do DataJud.
WIKI_DA_CHAVE = "https://datajud-wiki.cnj.jus.br/api-publica/acesso"


def _motivo_do_cnj(exc: Exception) -> str | None:
    """O motivo que o Elasticsearch do DataJud dá ao recusar a chave; ``None`` se o corpo não o traz.

    No 401 de 09/12/2026 (``tests/datajud/samples/listar_processos/chave_invalidada_401.json``),
    ``additional_unsuccessful_credentials`` diz que a chave foi invalidada, e ``reason``, só
    que a autenticação falhou.
    """
    resposta = exc.response if isinstance(exc, requests.HTTPError) else None
    corpo = None if resposta is None else corpo_json(resposta)
    erro = corpo.get("error") if isinstance(corpo, dict) else None
    if not isinstance(erro, dict):
        return None
    motivo = erro.get("additional_unsuccessful_credentials") or erro.get("reason")
    return motivo if isinstance(motivo, str) and motivo else None


def explicar_chave_recusada(exc: Exception, *, chave_padrao: bool) -> str:
    """O que fazer depois do 401: o CNJ troca a chave pública, e a vigente se passa em ``api_key=``."""
    motivo = _motivo_do_cnj(exc)
    origem = "A chave padrão do juscraper" if chave_padrao else "A chave passada em api_key="
    return (
        f"{origem} foi recusada pelo CNJ (HTTP 401{f': {motivo}' if motivo else ''}). O CNJ troca a chave "
        f"pública da API de tempos em tempos e publica a vigente em {WIKI_DA_CHAVE}; passe-a em "
        "jus.scraper('datajud', api_key='<chave>')."
    )
