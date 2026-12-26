"""Converte respostas do PDPJ em linhas e conserva o CNJ consultado na coluna ``processo``."""
from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

from ...common.cnj import cnj_formatado
from ...common.datas import ler_data_e_hora_iso

logger = logging.getLogger(__name__)


# As datas da API vêm em ISO com hora e sem fuso (``2019-07-10T17:26:36.247``): cada uma sai em
# ``data_*`` (``date``) e em ``data_hora_*`` (``datetime``), com a hora como a API a grava.


def build_processo_row(
    detalhe: dict[str, Any],
    cnj_pesquisado: str,
) -> dict[str, Any]:
    """Extrai as colunas de :meth:`PdpjScraper.cpopg` e preserva o JSON completo em ``detalhes``."""
    atualizacao, hora_da_atualizacao = ler_data_e_hora_iso(detalhe.get("dataHoraAtualizacao"))
    return {
        "processo": cnj_pesquisado,
        "numero_processo": detalhe.get("numeroProcesso"),
        "id": detalhe.get("id"),
        "sigla_tribunal": detalhe.get("siglaTribunal"),
        "segmento_justica": detalhe.get("segmentoJustica"),
        "nivel_sigilo": detalhe.get("nivelSigilo"),
        "data_atualizacao": atualizacao,
        "data_hora_atualizacao": hora_da_atualizacao,
        "detalhes": detalhe,
    }


def _objetos(json_data: dict[str, Any], chave: str) -> list[dict[str, Any]]:
    """Os objetos da lista ``chave`` da resposta; ``null``, lista ausente e item que não é objeto ficam de fora."""
    return [item for item in json_data.get(chave) or [] if isinstance(item, dict)]


def build_documento_rows(
    json_data: dict[str, Any] | None,
    cnj_pesquisado: str,
) -> list[dict[str, Any]]:
    """Converte cada item de ``documentos`` com :func:`_document_to_row`."""
    if not json_data:
        return []
    numero_processo = json_data.get("numeroProcesso")
    rows: list[dict[str, Any]] = []
    for doc in json_data.get("documentos", []) or []:
        row = _document_to_row(doc, cnj_pesquisado, numero_processo)
        if row is not None:
            rows.append(row)
    return rows


def build_movimento_rows(
    json_data: dict[str, Any] | None,
    cnj_pesquisado: str,
) -> list[dict[str, Any]]:
    """Cada movimento da resposta vira uma linha do DataFrame."""
    json_data = json_data or {}
    numero_processo = json_data.get("numeroProcesso")
    rows: list[dict[str, Any]] = []
    for mov in _objetos(json_data, "movimentos"):
        tipo = mov.get("tipo") or {}
        classe = mov.get("classe") or {}
        data, data_hora = ler_data_e_hora_iso(mov.get("dataHora"))
        rows.append({
            "processo": cnj_pesquisado,
            "numero_processo": numero_processo,
            "sequencia": mov.get("sequencia"),
            "data": data,
            "data_hora": data_hora,
            "id_codex": mov.get("idCodex"),
            "id_origem": mov.get("idOrigem"),
            "descricao": mov.get("descricao"),
            "tipo_id": tipo.get("id"),
            "tipo_nome": tipo.get("nome"),
            "tipo_hierarquia": tipo.get("hierarquia"),
            "classe_codigo": classe.get("codigo"),
            "classe_descricao": classe.get("descricao"),
            "_raw": mov,
        })
    return rows


def build_parte_rows(
    json_data: dict[str, Any] | None,
    cnj_pesquisado: str,
) -> list[dict[str, Any]]:
    """Cada parte da resposta vira uma linha do DataFrame."""
    json_data = json_data or {}
    numero_processo = json_data.get("numeroProcesso")
    rows: list[dict[str, Any]] = []
    for parte in _objetos(json_data, "partes"):
        documentos = parte.get("documentosPrincipais") or []
        doc_principal = documentos[0] if documentos else {}
        rows.append({
            "processo": cnj_pesquisado,
            "numero_processo": numero_processo,
            "polo": parte.get("polo"),
            "tipo_parte": parte.get("tipoParte"),
            "situacao": parte.get("situacao"),
            "nome": parte.get("nome"),
            "tipo_pessoa": parte.get("tipoPessoa"),
            "documento_numero": doc_principal.get("numero"),
            "documento_tipo": doc_principal.get("tipo"),
            "_raw": parte,
        })
    return rows


def parse_pesquisa_response(
    json_data: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], list[Any] | None, int | None]:
    """Devolve uma linha por objeto de ``content``, o cursor ``searchAfter`` e o total informado."""
    if not json_data:
        return [], None, None
    rows: list[dict[str, Any]] = []
    for item in _objetos(json_data, "content"):
        atualizacao, hora_da_atualizacao = ler_data_e_hora_iso(item.get("dataHoraAtualizacao"))
        ultimo_movimento, hora_do_ultimo_movimento = ler_data_e_hora_iso(item.get("dataHoraUltimoMovimento"))
        primeiro_ajuizamento, hora_do_primeiro_ajuizamento = ler_data_e_hora_iso(
            item.get("dataHoraPrimeiroAjuizamento")
        )
        rows.append({
            "processo": cnj_formatado(item.get("numeroProcesso")),
            "id": item.get("id"),
            "sigla_tribunal": item.get("siglaTribunal"),
            "segmento_justica": item.get("segmentoJustica"),
            "data_atualizacao": atualizacao,
            "data_hora_atualizacao": hora_da_atualizacao,
            "data_ultimo_movimento": ultimo_movimento,
            "data_hora_ultimo_movimento": hora_do_ultimo_movimento,
            "data_primeiro_ajuizamento": primeiro_ajuizamento,
            "data_hora_primeiro_ajuizamento": hora_do_primeiro_ajuizamento,
            "_raw": item,
        })
    search_after = json_data.get("searchAfter")
    total = json_data.get("total")
    if not isinstance(total, int):
        total = None
    return rows, search_after, total


def _iter_documents(details: dict[str, Any]) -> Iterator[Any]:
    """Itera documentos do topo e das tramitacoes na ordem da API."""
    top_documents = details.get("documentos")
    if isinstance(top_documents, list):
        yield from top_documents
    traversals = details.get("tramitacoes")
    if not isinstance(traversals, list):
        return
    for traversal in traversals:
        if isinstance(traversal, dict) and isinstance(traversal.get("documentos"), list):
            yield from traversal["documentos"]


def _document_to_row(
    document: object,
    process: object,
    process_number: object,
) -> dict[str, Any] | None:
    """Converte um documento de ``documentos`` ou ``cpopg`` na mesma linha. Ignora itens que não são objetos."""
    if not isinstance(document, dict):
        return None
    file_data = document.get("arquivo") or {}
    document_type = document.get("tipo") or {}
    juntada, hora_da_juntada = ler_data_e_hora_iso(document.get("dataHoraJuntada"))
    return {
        "processo": process,
        "numero_processo": process_number,
        "id_documento": document.get("id"),
        "id_codex": document.get("idCodex"),
        "id_origem": document.get("idOrigem"),
        "sequencia": document.get("sequencia"),
        "data_juntada": juntada,
        "data_hora_juntada": hora_da_juntada,
        "nome": document.get("nome"),
        "nivel_sigilo": document.get("nivelSigilo"),
        "tipo_codigo": document_type.get("codigo"),
        "tipo_nome": document_type.get("nome"),
        "arquivo_id": file_data.get("id"),
        "arquivo_tipo": file_data.get("tipo"),
        "arquivo_tamanho": file_data.get("tamanho"),
        "arquivo_tamanho_texto": file_data.get("tamanhoTexto"),
        "arquivo_paginas": file_data.get("quantidadePaginas"),
        "_raw": document,
    }


# Colunas de cada tipo de linha, para o DataFrame sem linha sair com elas. Os
# builders leem tudo com ``.get``: o item vazio dá a linha com todas as chaves.
COLUNAS_PROCESSO = tuple(build_processo_row({}, ""))
COLUNAS_DOCUMENTO = tuple(build_documento_rows({"documentos": [{}]}, "")[0])
COLUNAS_MOVIMENTO = tuple(build_movimento_rows({"movimentos": [{}]}, "")[0])
COLUNAS_PARTE = tuple(build_parte_rows({"partes": [{}]}, "")[0])
COLUNAS_PESQUISA = tuple(parse_pesquisa_response({"content": [{}]})[0][0])
