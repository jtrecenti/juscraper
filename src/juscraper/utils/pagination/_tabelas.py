"""Serialização de DataFrames da ``retomada=`` em JSON com gzip, só com a biblioteca padrão.

Cada bloco guarda os nomes, os tipos (``dtype``) e os valores de cada coluna.
Valores que o JSON não representa (``date``, ``Timestamp``, ``NaT``, ``pd.NA``,
escalares do numpy) são marcados e restaurados no tipo original.
"""
from __future__ import annotations

import gzip
import json
from collections.abc import Callable, Iterable
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from ...core.tabelas import juntar_tabelas

_MARCA = "__juscraper__"


def _marcar(valor: object) -> object:
    """Converte um valor fora do JSON em ``{_MARCA: tipo, "v": texto}``."""
    if valor is pd.NaT or valor is pd.NA:
        return {_MARCA: str(valor)}
    if isinstance(valor, date):
        tipo = "Timestamp" if isinstance(valor, pd.Timestamp) else "datetime" if isinstance(valor, datetime) else "date"
        marca = {_MARCA: tipo, "v": valor.isoformat()}
        if isinstance(valor, pd.Timestamp) and valor.tz is not None:
            marca["tz"] = str(valor.tz)
        return marca
    if isinstance(valor, (np.ndarray, np.generic)):
        return valor.tolist()
    return str(valor)


def _desmarcar(objeto: dict[str, Any]) -> object:
    """Restaura um valor marcado por :func:`_marcar`; dicionários comuns passam iguais."""
    tipo = objeto.get(_MARCA)
    if tipo is None:
        return objeto

    if tipo in ("NaT", "<NA>"):
        return pd.NaT if tipo == "NaT" else pd.NA
    if tipo == "Timestamp":
        momento = pd.Timestamp(objeto["v"])
        return momento.tz_convert(objeto["tz"]) if "tz" in objeto else momento
    if tipo == "datetime":
        return datetime.fromisoformat(objeto["v"])
    return date.fromisoformat(objeto["v"])


def em_bytes(tabela: pd.DataFrame) -> bytes:
    """Serializa ``tabela`` em JSON com gzip, preservando nomes e tipos das colunas."""
    dados = {
        "colunas": [str(coluna) for coluna in tabela.columns],
        "tipos": [str(tipo) for tipo in tabela.dtypes],
        "valores": [tabela.iloc[:, i].tolist() for i in range(tabela.shape[1])],
    }
    texto = json.dumps(dados, ensure_ascii=False, default=_marcar)
    return gzip.compress(texto.encode("utf-8"), compresslevel=6, mtime=0)


def _ler(conteudo: bytes) -> dict[str, Any]:
    dados: dict[str, Any] = json.loads(gzip.decompress(conteudo), object_hook=_desmarcar)
    return dados


def valor_da_primeira_linha(conteudo: bytes, coluna: str) -> object:
    """O valor de ``coluna`` na primeira linha da tabela serializada; ``None`` sem a coluna ou sem linha."""
    dados = _ler(conteudo)
    if coluna not in dados["colunas"]:
        return None
    valores = dados["valores"][dados["colunas"].index(coluna)]
    return valores[0] if valores else None


def tabela_de_bytes(conteudo: bytes) -> pd.DataFrame:
    """A tabela serializada por :func:`em_bytes`."""
    return _para_pandas(**_ler(conteudo))


def _para_pandas(colunas: list[str], tipos: list[str], valores: list[list[Any]]) -> pd.DataFrame:
    series = [pd.Series(coluna, dtype=tipo) for coluna, tipo in zip(valores, tipos, strict=True)]
    tabela = pd.concat(series, axis=1, ignore_index=True) if series else pd.DataFrame()
    tabela.columns = pd.Index(colunas)
    return tabela


def _grupos(blocos: Iterable[bytes]) -> list[pd.DataFrame]:
    """Lê os blocos e agrupa os seguidos de mesmo esquema antes de montar os DataFrames."""
    grupos: list[dict[str, Any]] = []
    for bloco in blocos:
        lida = _ler(bloco)
        if grupos and (grupos[-1]["colunas"], grupos[-1]["tipos"]) == (lida["colunas"], lida["tipos"]):
            for juntos, novos in zip(grupos[-1]["valores"], lida["valores"], strict=True):
                juntos.extend(novos)
        else:
            grupos.append(lida)
    return [_para_pandas(**grupo) for grupo in grupos]


def _coluna_de_datas(coluna: pd.Series) -> bool:
    """Coluna ``object`` com alguma ``date`` (não ``datetime``), como ``data_publicacao`` do TJPE."""
    return coluna.dtype == object and any(
        isinstance(valor, date) and not isinstance(valor, datetime) for valor in coluna
    )


def juntar(blocos: Iterable[bytes], vazia: Callable[[], pd.DataFrame]) -> pd.DataFrame:
    """Concatena as tabelas serializadas em ``blocos`` na ordem; devolve ``vazia()`` sem blocos."""
    tabelas = _grupos(blocos)
    if not tabelas:
        return vazia()
    juntas = juntar_tabelas(tabelas, tabelas[0])
    cheias = [set(tabela.columns) for tabela in tabelas if not tabela.empty]
    comuns = set.intersection(*cheias) if cheias else set(juntas.columns)
    for coluna in juntas.columns:
        if coluna not in comuns and _coluna_de_datas(juntas[coluna]):
            juntas[coluna] = juntas[coluna].where(juntas[coluna].notna(), pd.NaT)
    return juntas
