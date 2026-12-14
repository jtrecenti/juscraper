"""As tabelas da pasta de ``retomada=``: gravação de cada unidade em JSON com gzip e leitura da pasta inteira.

Só a biblioteca padrão: cada arquivo guarda os nomes e os tipos (``dtype``) das
colunas e os valores de cada uma. O que o JSON não tem (``date``,
``Timestamp``, ``NaT``, ``pd.NA``, escalares do numpy) vai marcado e volta como
era, e a coluna volta no tipo gravado: a tabela lida da pasta é a que o parse
entregou, com a ``datetime64[s]``, o fuso, a coluna de tipos misturados (o
``codigoClasseCnj`` do TJDFT) e a de listas e dicionários (``destinatarios``
do ComunicaCNJ).
"""
from __future__ import annotations

import gzip
import json
from collections.abc import Callable, Iterable
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd

EXTENSAO = ".json.gz"
"""A extensão do arquivo da tabela de cada unidade."""

_MARCA = "__juscraper__"
"""A chave do dicionário que leva um valor que o JSON não tem (:func:`_marcar`)."""


def _marcar(valor: object) -> object:
    """O valor que o JSON não tem, como ``{_MARCA: tipo, "v": texto}``; chamado pelo ``json.dumps``."""
    import numpy as np  # noqa: PLC0415 - o pacote de paginação não carrega o numpy no import
    import pandas as pd  # noqa: PLC0415 - idem

    if valor is pd.NaT or valor is pd.NA:
        return {_MARCA: str(valor)}  # "NaT" e "<NA>"
    if isinstance(valor, date):  # o ``Timestamp`` e o ``datetime`` também são ``date``
        tipo = "Timestamp" if isinstance(valor, pd.Timestamp) else "datetime" if isinstance(valor, datetime) else "date"
        marca = {_MARCA: tipo, "v": valor.isoformat()}
        if isinstance(valor, pd.Timestamp) and valor.tz is not None:
            marca["tz"] = str(valor.tz)
        return marca
    if isinstance(valor, (np.ndarray, np.generic)):
        return valor.tolist()  # o escalar do numpy vira o do Python
    return str(valor)


def _desmarcar(objeto: dict[str, Any]) -> object:
    """O valor marcado por :func:`_marcar` de volta; o dicionário comum passa igual. ``object_hook`` do JSON."""
    tipo = objeto.get(_MARCA)
    if tipo is None:
        return objeto
    import pandas as pd  # noqa: PLC0415 - o pacote de paginação não carrega o pandas no import

    if tipo in ("NaT", "<NA>"):
        return pd.NaT if tipo == "NaT" else pd.NA
    if tipo == "Timestamp":
        momento = pd.Timestamp(objeto["v"])
        return momento.tz_convert(objeto["tz"]) if "tz" in objeto else momento
    if tipo == "datetime":
        return datetime.fromisoformat(objeto["v"])
    return date.fromisoformat(objeto["v"])


def em_bytes(tabela: pd.DataFrame) -> bytes:
    """A tabela em JSON com gzip: os nomes, os tipos e os valores de cada coluna.

    O ``mtime=0`` deixa os bytes iguais para a mesma tabela (o índice guarda o sha256 deles).
    """
    dados = {
        "colunas": [str(coluna) for coluna in tabela.columns],
        "tipos": [str(tipo) for tipo in tabela.dtypes],
        "valores": [tabela.iloc[:, i].tolist() for i in range(tabela.shape[1])],
    }
    texto = json.dumps(dados, ensure_ascii=False, default=_marcar)
    return gzip.compress(texto.encode("utf-8"), compresslevel=6, mtime=0)


def _ler(arquivo: Path) -> dict[str, Any]:
    dados: dict[str, Any] = json.loads(gzip.decompress(arquivo.read_bytes()), object_hook=_desmarcar)
    return dados


def _para_pandas(colunas: list[str], tipos: list[str], valores: list[list[Any]]) -> pd.DataFrame:
    """A tabela com cada coluna no tipo gravado; a ``object`` guarda o de cada valor (o ``int`` ao lado do ``None``)."""
    import pandas as pd  # noqa: PLC0415 - o pacote de paginação não carrega o pandas no import

    series = [pd.Series(coluna, dtype=tipo) for coluna, tipo in zip(valores, tipos, strict=True)]
    tabela = pd.concat(series, axis=1, ignore_index=True) if series else pd.DataFrame()
    tabela.columns = pd.Index(colunas)
    return tabela


def _grupos(pasta: Path, arquivos: Iterable[str]) -> list[pd.DataFrame]:
    """As tabelas dos ``arquivos``; as seguidas com as mesmas colunas e tipos viram uma só.

    Numa pasta de centenas de milhares de páginas, montar uma tabela do pandas
    por página custaria mais que ler os arquivos.
    """
    grupos: list[dict[str, Any]] = []
    for arquivo in arquivos:
        lida = _ler(pasta / arquivo)
        if grupos and (grupos[-1]["colunas"], grupos[-1]["tipos"]) == (lida["colunas"], lida["tipos"]):
            for juntos, novos in zip(grupos[-1]["valores"], lida["valores"], strict=True):
                juntos.extend(novos)
        else:
            grupos.append(lida)
    return [_para_pandas(**grupo) for grupo in grupos]


def _coluna_de_datas(coluna: pd.Series) -> bool:
    """A coluna ``object`` com alguma ``date`` (e não ``datetime``), como a ``data_publicacao`` do TJPE."""
    return coluna.dtype == object and any(
        isinstance(valor, date) and not isinstance(valor, datetime) for valor in coluna
    )


def juntar(pasta: Path, arquivos: Iterable[str], vazia: Callable[[], pd.DataFrame]) -> pd.DataFrame:
    """As tabelas dos ``arquivos`` da ``pasta``, juntas na ordem; ``vazia()`` sem arquivo.

    A coluna de data que falta numa página (no TJPE, ``data_publicacao`` nos
    eletrônicos) volta ``NaT`` nas linhas dela, como no parse das páginas
    juntas, e não o ``nan`` com que o pandas preenche a coluna ausente.
    """
    import pandas as pd  # noqa: PLC0415 - o pacote de paginação não carrega o pandas no import

    from ...core.parse_utils import juntar_tabelas  # noqa: PLC0415 - carrega o pandas, que o pacote adia

    tabelas = _grupos(pasta, arquivos)
    if not tabelas:
        return vazia()
    juntas = juntar_tabelas(tabelas, tabelas[0])
    cheias = [set(tabela.columns) for tabela in tabelas if not tabela.empty]
    comuns = set.intersection(*cheias) if cheias else set(juntas.columns)
    for coluna in juntas.columns:
        if coluna not in comuns and _coluna_de_datas(juntas[coluna]):
            juntas[coluna] = juntas[coluna].where(juntas[coluna].notna(), pd.NaT)
    return juntas
