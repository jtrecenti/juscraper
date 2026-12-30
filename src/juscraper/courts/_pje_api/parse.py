"""Parser dos envelopes JSON da consulta pública do PJe (API ``/v1``), do 1º e do 2º grau."""
from __future__ import annotations

import re
from typing import Any

from juscraper.common.sob_demanda import pd

from ...common.datas import ler_data_e_hora_br
from ...common.texto import normalizar_texto
from ...core.tabelas import coerce_iso_date_and_datetime_columns, tabela

# Chave da API -> chave de saída de cada parte; ``procuradoriaDomicilio`` fica de fora, sem uso para a consulta.
_CAMPOS_PARTE = {
    "participante": "participante",
    "nome": "nome",
    "tipo": "tipo",
    "situacao": "situacao",
    "principal": "principal",
    "procuradoria": "procuradoria",
    "segredoJustica": "segredo_justica",
}

# Prefixo de data na descrição dos documentos: "22/09/2026 13:33:36 - SENTENÇA (SENTENÇA)".
_DOC_DESCRICAO_RE = re.compile(r"^(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2})\s+-\s+(.+)$", re.DOTALL)


def _texto(valor: object) -> str | None:
    """Tira espaços das pontas de cada linha (a quebra entre assuntos fica) e troca ``""`` por ``None``."""
    if valor is None:
        return None
    # O C1 antes: o ``splitlines`` tomaria por fim de linha o ``\x85``, as reticências do windows-1252.
    texto = "\n".join(linha.strip() for linha in normalizar_texto(str(valor)).strip().splitlines())
    return texto or None


def _itens(paginas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Concatena o ``result`` de todas as páginas de um recurso."""
    itens: list[dict[str, Any]] = []
    for pagina in paginas:
        itens.extend(pagina.get("result") or [])
    return itens


itens_das_paginas = _itens


def _parse_partes(paginas: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if paginas is None:
        return None
    return [{saida: item.get(chave) for chave, saida in _CAMPOS_PARTE.items()} for item in _itens(paginas)]


def _parse_movimentacoes(paginas: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """Lista ``[{data, data_hora, descricao, documento}]``, na ordem da API (mais recente primeiro)."""
    if paginas is None:
        return None
    movimentacoes: list[dict[str, Any]] = []
    for item in _itens(paginas):
        # "dd/mm/aaaa hh:mm:ss": o dia em ``date`` e a data com a hora em ``datetime``.
        data, data_hora = ler_data_e_hora_br(item.get("dataAtualizacao"))
        movimentacoes.append(
            {
                "data": data,
                "data_hora": data_hora,
                "descricao": _texto(item.get("movimento")),
                "documento": _texto(item.get("documento")),
            }
        )
    return movimentacoes


def _parse_documentos(paginas: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """Lista ``[{id, data, data_hora, descricao, binario}]``, com a data tirada do início da descrição, se houver.

    ``id`` é o token de :func:`juscraper.courts._pje_api.download.baixar_documento`.
    """
    if paginas is None:
        return None
    documentos: list[dict[str, Any]] = []
    for item in _itens(paginas):
        descricao = _texto(item.get("descricao"))
        texto_da_data = None
        if descricao:
            m = _DOC_DESCRICAO_RE.match(descricao)
            if m:
                texto_da_data, descricao = m.group(1), m.group(2).strip()
        data, data_hora = ler_data_e_hora_br(texto_da_data)
        documentos.append(
            {
                "id": item.get("id"),
                "data": data,
                "data_hora": data_hora,
                "descricao": descricao,
                "binario": item.get("binario"),
            }
        )
    return documentos


COLUNAS_DETALHE: tuple[str, ...] = (
    "processo",
    "classe",
    "assunto",
    "data_distribuicao",
    "data_hora_distribuicao",
    "orgao_julgador",
    "orgao_julgador_colegiado",
    "jurisdicao",
    "endereco_orgao",
    "polo_ativo",
    "polo_passivo",
    "outros_interessados",
    "movimentacoes",
    "documentos",
)
"""Colunas de :func:`parse_processo`, na ordem; o DataFrame as traz mesmo sem nenhum CNJ lido."""


def parse_processo(bruto: dict[str, Any]) -> dict[str, Any]:
    """Transforma o bruto de um processo num registro plano.

    Recurso sem itens vira lista vazia, e recurso que falhou (``None`` no bruto) vira ``None``.
    """
    dados = (bruto.get("dados") or {}).get("result") or {}
    return {
        "processo": _texto(dados.get("numeroProcesso")),
        "classe": _texto(dados.get("classeJudicial")),
        "assunto": _texto(dados.get("assunto")),
        # ISO com hora (``2025-09-24T15:10:17.231``): :func:`tabela_de_processos` tira dela a
        # ``data_hora_distribuicao``.
        "data_distribuicao": _texto(dados.get("dataDistribuicao")),
        "orgao_julgador": _texto(dados.get("orgaoJulgador")),
        "orgao_julgador_colegiado": _texto(dados.get("orgaoJulgadorColegiado")),
        "jurisdicao": _texto(dados.get("jurisdicao")),
        "endereco_orgao": _texto(dados.get("endereco")),
        "polo_ativo": _parse_partes(bruto.get("poloAtivo")),
        "polo_passivo": _parse_partes(bruto.get("poloPassivo")),
        "outros_interessados": _parse_partes(bruto.get("outrosInteressados")),
        "movimentacoes": _parse_movimentacoes(bruto.get("movimentacoes")),
        "documentos": _parse_documentos(bruto.get("documentos")),
    }


def tabela_de_processos(linhas: list[dict[str, Any]], colunas: list[str]) -> pd.DataFrame:
    """O DataFrame das linhas de :func:`parse_processo`, com ``data_distribuicao`` em ``date`` e a hora em ``datetime``.

    A hora fica em ``data_hora_distribuicao``. Sem linha, vazio com ``colunas``.
    """
    return coerce_iso_date_and_datetime_columns(tabela(linhas, colunas), ["data_distribuicao"])
