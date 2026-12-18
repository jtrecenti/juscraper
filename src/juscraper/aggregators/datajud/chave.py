"""A chave pública da API do DataJud recusada pelo CNJ (HTTP 401): o que dizer a quem usa a biblioteca."""
from __future__ import annotations

from collections.abc import Sequence

import requests

from ...core.exceptions import CredencialRecusadaError, causa_original
from ...core.failures import anotar_falhas_anteriores, descrever_erro
from ...core.parse_utils import corpo_json_objeto

#: Página do CNJ que publica a chave pública vigente da API do DataJud.
WIKI_DA_CHAVE = "https://datajud-wiki.cnj.jus.br/api-publica/acesso"


def _motivo_do_cnj(exc: Exception) -> str | None:
    """O motivo que o Elasticsearch do DataJud dá ao recusar a chave; ``None`` se o corpo não o traz.

    No 401 de 09/12/2026 (``tests/datajud/samples/listar_processos/chave_invalidada_401.json``),
    ``additional_unsuccessful_credentials`` diz que a chave foi invalidada, e ``reason``, só
    que a autenticação falhou.
    """
    resposta = exc.response if isinstance(exc, requests.HTTPError) else None
    erro = None if resposta is None else corpo_json_objeto(resposta).get("error")
    if not isinstance(erro, dict):
        return None
    motivo = erro.get("additional_unsuccessful_credentials") or erro.get("reason")
    return motivo if isinstance(motivo, str) and motivo else None


def explicar_chave_recusada(exc: Exception, *, chave_padrao: bool) -> str:
    """O que fazer depois do 401: o CNJ troca a chave pública, e a vigente se passa em ``api_key=``.

    Com a chave padrão, diz também para atualizar o juscraper: a versão que
    acompanha a troca traz a chave nova em ``DEFAULT_API_KEY``.
    """
    motivo = _motivo_do_cnj(exc)
    origem = "A chave padrão do juscraper" if chave_padrao else "A chave passada em api_key="
    atualizar = (
        " Ou atualize o juscraper, cuja versão mais recente pode já trazer a chave vigente." if chave_padrao else ""
    )
    return (
        f"{origem} foi recusada pelo CNJ (HTTP 401{f': {motivo}' if motivo else ''}). O CNJ troca a chave "
        f"pública da API de tempos em tempos e publica a vigente em {WIKI_DA_CHAVE}; passe-a em "
        f"jus.scraper('datajud', api_key='<chave>').{atualizar}"
    )


def anotar_chave_recusada(
    exc: CredencialRecusadaError,
    falhas: Sequence[tuple[str, BaseException]],
    descricao: str,
    *,
    chave_padrao: bool,
    nao_consultados: str | None = None,
) -> None:
    """Anota no 401 as ``falhas`` anteriores, os aliases ``nao_consultados`` e o que fazer com a chave.

    Cada falha anterior, ``(alias, exceção)``, entra na nota pela falha
    original (:func:`~juscraper.core.exceptions.causa_original`, que atravessa
    o ``ColetaParcialError`` do alias) com o ``repr`` e as notas
    (:func:`~juscraper.core.failures.descrever_erro`), e não pelo motivo da
    coluna ``error`` nem pelo texto do ``ColetaParcialError``, cujo
    ``.resultado`` o 401 não traz.
    """
    anteriores = [f"{alias}: {descrever_erro(causa_original(erro))}" for alias, erro in falhas]
    anotar_falhas_anteriores(exc, anteriores, descricao)
    if nao_consultados:
        exc.add_note(nao_consultados)
    exc.add_note(explicar_chave_recusada(exc, chave_padrao=chave_padrao))
