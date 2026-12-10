"""As linhas de :meth:`~.client.DatajudScraper.contar_processos`: a contagem de cada alias, ou a falha dela."""
from __future__ import annotations

import logging
from typing import Any, NamedTuple

from ...core.failures import (
    MOTIVO_RESPOSTA_PARCIAL,
    ErroComMotivo,
    anotar_falhas_anteriores,
    descrever_erro,
    e_token_invalido,
)
from .chave import explicar_chave_recusada
from .paginacao import _descrever_resposta_parcial
from .parse import contagem_da_resposta

logger = logging.getLogger(__name__)


class RespostaParcialError(RuntimeError, ErroComMotivo):
    """A resposta 200 parcial do Elasticsearch (``_shards.failed > 0`` ou ``timed_out``): a contagem pode sair menor."""

    motivo = MOTIVO_RESPOSTA_PARCIAL


class ContagemForaDaFormaError(TypeError, ErroComMotivo):
    """A resposta 200 sem a contagem em ``hits.total`` (uma lista, por exemplo): JSON na forma errada."""

    motivo = "json_invalido"


class Contagem(NamedTuple):
    """A linha de um alias de ``contar_processos``, com o motivo da falha (``None`` na contagem lida)."""

    linha: dict[str, Any]
    motivo: str | None


def linha_de_falha(tribunal: str, alias: str, motivo: str | None, causa: object) -> dict[str, Any]:
    """A linha do tribunal cuja contagem falhou, com ``motivo`` em ``error``; ``causa`` vai para o log."""
    logger.warning("DataJud: contagem do alias %s falhou: %s", alias, causa)
    return {"tribunal": tribunal, "alias": alias, "count": None, "relation": None, "error": motivo}


def linha_da_contagem(tribunal_sigla: str, alias: str, api_response: dict[str, Any]) -> dict[str, Any]:
    """A linha do alias que respondeu com a contagem completa.

    Raises:
        RespostaParcialError: A resposta parcial, cuja contagem pode sair
            menor que a real, como a página parcial de ``listar_processos``.
        ContagemForaDaFormaError: O JSON sem a contagem.
    """
    # Antes do formato: resposta parcial é a causa, mesmo se ``hits.total`` vier faltando.
    parcial = _descrever_resposta_parcial(api_response, "a contagem pode estar incompleta")
    if parcial:
        raise RespostaParcialError(parcial)
    try:
        count, relation = contagem_da_resposta(api_response)
    except TypeError as exc:  # ``json_invalido``, como no JusBR e na PDPJ
        raise ContagemForaDaFormaError(str(exc)) from exc
    return {"tribunal": tribunal_sigla, "alias": alias, "count": count, "relation": relation, "error": None}


def relancar_se_token_invalido(
    exc: Exception, falhas: list[tuple[str, BaseException]], *, chave_padrao: bool
) -> None:
    """Relança o 401 da contagem, com as ``falhas`` anteriores e o que fazer em notas.

    Cada falha anterior, ``(alias, exceção)``, entra na nota pela exceção
    (:func:`~juscraper.core.failures.descrever_erro`), e não pelo motivo da
    coluna ``error``.

    Raises:
        requests.HTTPError: O próprio ``exc``, quando é o 401 da chave inválida.
    """
    if e_token_invalido(exc):
        anteriores = [f"{alias}: {descrever_erro(erro)}" for alias, erro in falhas]
        anotar_falhas_anteriores(exc, anteriores, "contagem(ns) de tribunal")
        exc.add_note(explicar_chave_recusada(exc, chave_padrao=chave_padrao))
        raise exc
