"""Parse das respostas da API do JusBR, cuja forma os ``fetch_*`` de :mod:`.download` já conferiram."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from juscraper.common.sob_demanda import np

from ...common.cnj import cnj_formatado

logger = logging.getLogger(__name__)


def parse_process_list_response(json_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Devolve os processos da chave ``content`` da listagem."""
    processos: list[dict[str, Any]] = json_data["content"]
    return processos


def parse_process_details_response(
    json_data: dict[str, Any] | list[dict[str, Any]],
    cnj_searched: str,
) -> dict[str, Any]:
    """Monta a linha de :meth:`JusbrScraper.cpopg`; de uma lista de detalhes, usa só o primeiro, com aviso."""
    if isinstance(json_data, dict):
        detalhes = json_data
    else:
        detalhes = json_data[0]
        if len(json_data) > 1:
            logger.warning(
                "A API de detalhes devolveu uma lista com %d itens para o CNJ %s; só o primeiro é usado.",
                len(json_data), cnj_searched,
            )
    return {
        'processo': cnj_formatado(cnj_searched),
        'numeroProcesso': detalhes.get('numeroProcesso'),
        'idCodexTribunal': detalhes.get('idCodexTribunal'),
        'detalhes': detalhes,
    }


def _lista_de_documentos(objeto: object, local: str, numero_processo: str) -> list[Any]:
    """A lista ``documentos`` do ``objeto``; vazia sem ela, e com aviso no log quando não é lista.

    A lista lida da pasta da retomada volta como ``np.ndarray``.
    """
    metadados = objeto.get('documentos') if isinstance(objeto, dict) else None
    if isinstance(metadados, np.ndarray):
        metadados = metadados.tolist()
    if metadados is None or isinstance(metadados, list):
        return metadados or []
    logger.warning(
        "Metadados em %s não são uma lista para o processo %s. Conteúdo: %s",
        local, numero_processo, str(metadados)[:100],
    )
    return []


def _objetos(itens: list[Any], numero_processo: str) -> list[dict[str, Any]]:
    """Os itens que são objeto; o que não é sai com aviso no log."""
    objetos: list[dict[str, Any]] = []
    for item in itens:
        if isinstance(item, dict):
            objetos.append(item)
        else:
            logger.warning(
                "Item na lista de documentos não é um dicionário para o processo %s. Item: %s",
                numero_processo, str(item)[:100],
            )
    return objetos


def documentos_do_detalhe(detalhes: dict[str, Any], numero_processo: str) -> list[dict[str, Any]]:
    """Os metadados dos documentos da primeira lista com objeto, na precedência do JusBR."""
    candidatas = (
        ('dadosBasicos.documentos', detalhes.get('dadosBasicos')),
        ('documentos', detalhes),
        ('tramitacaoAtual.documentos', detalhes.get('tramitacaoAtual')),
    )
    for local, objeto in candidatas:
        documentos = _objetos(_lista_de_documentos(objeto, local, numero_processo), numero_processo)
        if documentos:
            return documentos
    logger.warning(
        "Lista válida de metadados de documentos não encontrada para o processo %s. "
        "Conteúdo de 'detalhes' (início): %s",
        numero_processo, str(detalhes)[:200],
    )
    return []


def uuid_do_href(href: object) -> str | None:
    """O identificador logo depois de ``/documentos/`` no ``href``; ``None`` sem ele."""
    if not isinstance(href, str):
        return None
    _, marcador, depois = href.partition('/documentos/')
    if not marcador:
        return None
    return depois.partition('/')[0] or None


def uuid_do_documento(metadado: Mapping[str, Any]) -> str | None:
    """O uuid do documento, o do ``hrefTexto``, senão o do ``hrefBinario``: o da entrada do documento consultado.

    O ``idDocumento`` do metadado vem vazio nas respostas da API (o ``idCodex``
    é outro número); o uuid é o que o pedido do texto e do binário usa.
    """
    return uuid_do_href(metadado.get('hrefTexto')) or uuid_do_href(metadado.get('hrefBinario'))
