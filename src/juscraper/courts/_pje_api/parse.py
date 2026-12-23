"""Parser dos envelopes JSON da consulta pública do PJe (API ``/v1``), do 1º e do 2º grau."""
from __future__ import annotations

import re
from typing import Any

import pandas as pd

from ...core.tabelas import coerce_iso_date_columns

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
    texto = "\n".join(linha.strip() for linha in str(valor).strip().splitlines())
    return texto or None


def _itens(paginas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Concatena o ``result`` de todas as páginas de um recurso."""
    itens: list[dict[str, Any]] = []
    for pagina in paginas:
        itens.extend(pagina.get("result") or [])
    return itens


def _parse_partes(paginas: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if paginas is None:
        return None
    return [{saida: item.get(chave) for chave, saida in _CAMPOS_PARTE.items()} for item in _itens(paginas)]


def _parse_movimentacoes(paginas: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """Lista ``[{data, descricao, documento}]``, na ordem da API (mais recente primeiro)."""
    if paginas is None:
        return None
    return [
        {
            "data": _texto(item.get("dataAtualizacao")),
            "descricao": _texto(item.get("movimento")),
            "documento": _texto(item.get("documento")),
        }
        for item in _itens(paginas)
    ]


def _parse_documentos(paginas: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """Lista ``[{id, data, descricao, binario}]``, com a data tirada do início da descrição, se houver.

    ``id`` é o token de :func:`juscraper.courts._pje_api.download.baixar_documento`.
    """
    if paginas is None:
        return None
    documentos: list[dict[str, Any]] = []
    for item in _itens(paginas):
        descricao = _texto(item.get("descricao"))
        data = None
        if descricao:
            m = _DOC_DESCRICAO_RE.match(descricao)
            if m:
                data, descricao = m.group(1), m.group(2).strip()
        documentos.append(
            {
                "id": item.get("id"),
                "data": data,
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
        # ISO com hora (``2025-09-24T15:10:17.231``); vira ``date`` na tabela (:func:`tabela_de_processos`).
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
    """O DataFrame das linhas de :func:`parse_processo`, com ``data_distribuicao`` em ``date``.

    A hora (e o fuso, se vier) que a API manda junto com a data fica de fora; sem linha, vazio com ``colunas``.
    Lida célula a célula, sem o ``pd.to_datetime``: no pandas 2 ele esvazia a data depois de 2262, e com
    fusos misturados levanta ``ValueError`` e derruba o lote inteiro.
    """
    tabela = pd.DataFrame(linhas, columns=None if linhas else colunas)
    if "data_distribuicao" in tabela.columns:
        tabela["data_distribuicao"] = tabela["data_distribuicao"].map(
            lambda valor: valor.partition("T")[0] if isinstance(valor, str) else valor
        )
    return coerce_iso_date_columns(tabela, ["data_distribuicao"])
