"""As tabelas da pasta de ``retomada=`` em Parquet: gravação de cada unidade e leitura da pasta inteira."""
from __future__ import annotations

import io
import json
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pyarrow as pa
import pyarrow.parquet as pq

if TYPE_CHECKING:
    import pandas as pd

COLUNAS_JSON = b"juscraper:colunas_json"
"""Chave, nos metadados do Parquet, das colunas gravadas em JSON (:func:`em_parquet`)."""


def em_parquet(tabela: pd.DataFrame) -> bytes:
    """A tabela em Parquet; a coluna que o Arrow recusa vai como JSON, valor a valor.

    O Arrow exige um tipo por coluna, e o portal às vezes mistura (o TJDFT
    devolve ``codigoClasseCnj`` ora número, ora texto); a coluna de listas
    ou dicionários (``destinatarios`` do ComunicaCNJ) voltaria do Arrow como
    ``ndarray`` e com as chaves de toda a coluna em cada dicionário. Essas
    colunas vão como texto JSON, com o nome em :data:`COLUNAS_JSON` nos
    metadados, e :func:`_para_pandas` devolve cada valor como era.
    """
    recusas = (pa.ArrowInvalid, pa.ArrowTypeError, pa.ArrowNotImplementedError)
    try:  # o caso comum: o Arrow aceita a tabela, e só as colunas aninhadas vão em JSON
        arrow = pa.Table.from_pandas(tabela, preserve_index=False)
        em_json = [campo.name for campo in arrow.schema if pa.types.is_nested(campo.type)]
    except recusas:  # alguma coluna de tipos misturados: confere uma a uma
        em_json = [
            coluna for coluna, tipo in tabela.dtypes.items() if tipo.kind == "O" and _recusada(tabela[coluna], recusas)
        ]
    if em_json:
        tabela = tabela.assign(**{
            str(coluna): tabela[coluna].map(
                lambda valor: None if valor is None else json.dumps(valor, ensure_ascii=False, default=str)
            )
            for coluna in em_json
        })
        arrow = pa.Table.from_pandas(tabela, preserve_index=False)
        arrow = arrow.replace_schema_metadata({**(arrow.schema.metadata or {}), COLUNAS_JSON: json.dumps(em_json)})
    dados = io.BytesIO()
    pq.write_table(arrow, dados)
    return dados.getvalue()


def _recusada(coluna: pd.Series, recusas: tuple[type[Exception], ...]) -> bool:
    """Se a coluna vai em JSON: o Arrow a recusa (tipos misturados) ou a leria aninhada."""
    try:
        return bool(pa.types.is_nested(pa.array(coluna, from_pandas=True).type))
    except recusas:
        return True


def _para_pandas(lida: pa.Table) -> pd.DataFrame:
    """A tabela gravada, como o parse a entrega.

    A coluna gravada em JSON (:func:`em_parquet`) volta com o tipo de cada
    valor; a de ``date`` volta com ``None`` onde o parse tinha ``NaT``, que
    :func:`juntar` repõe. O Parquet não tem
    a unidade de segundos, e a coluna ``datetime64[s]`` (a do ``to_datetime``
    do pandas 3) voltaria ``datetime64[ms]``: ela volta na unidade que os
    metadados do pandas guardam.
    """
    tabela: pd.DataFrame = lida.to_pandas()
    for coluna in json.loads((lida.schema.metadata or {}).get(COLUNAS_JSON, b"[]")):
        tabela[coluna] = tabela[coluna].map(lambda valor: None if valor is None else json.loads(valor))
    _repor_unidades(tabela, lida.schema.pandas_metadata or {})
    return tabela


def _repor_unidades(tabela: pd.DataFrame, metadados: dict[str, Any]) -> None:
    """Põe de volta, no lugar, a unidade de cada coluna ``datetime64`` que os metadados do pandas guardam."""
    for coluna in metadados.get("columns", []):
        tipo, nome = coluna.get("numpy_type") or "", coluna["name"]
        if coluna.get("pandas_type") == "datetimetz":
            continue  # com fuso, o Arrow já devolve a unidade e o fuso gravados
        if re.fullmatch(r"datetime64\[\w+\]", tipo) and nome in tabela and tabela[nome].dtype != tipo:
            tabela[nome] = tabela[nome].astype(tipo)


def juntar(pasta: Path, arquivos: Iterable[str], vazia: Callable[[], pd.DataFrame]) -> pd.DataFrame:
    """As tabelas dos ``arquivos`` da ``pasta``, juntas na ordem; ``vazia()`` sem arquivo.

    As páginas seguidas de schema igual (o caso comum) se juntam em Arrow e
    passam ao pandas de uma vez: numa pasta de centenas de milhares de
    páginas, converter página a página custava o dobro do tempo. A coluna de
    data que falta numa página (no TJPE, ``data_publicacao`` nos eletrônicos)
    volta ``NaT`` nas linhas dela, como no parse das páginas juntas, e não
    o ``nan`` com que o pandas preenche a coluna ausente.
    """
    import pandas as pd  # noqa: PLC0415 - o pacote de paginação não carrega o pandas no import

    from ...core.parse_utils import juntar_tabelas  # noqa: PLC0415 - carrega o pandas, que o pacote adia

    grupos: list[list[pa.Table]] = []
    for arquivo in arquivos:
        lida = pq.read_table(pasta / arquivo)
        if grupos and grupos[-1][-1].schema.equals(lida.schema, check_metadata=True):
            grupos[-1].append(lida)
        else:
            grupos.append([lida])
    if not grupos:
        return vazia()
    tabelas = [_para_pandas(pa.concat_tables(grupo)) for grupo in grupos]
    juntas = juntar_tabelas(tabelas, tabelas[0])
    # O ``date32`` volta ``None`` onde o parse tinha ``NaT``, e a página sem a coluna, ``nan``: os dois viram ``NaT``.
    datas = {campo.name for grupo in grupos for campo in grupo[0].schema if pa.types.is_date(campo.type)}
    for coluna in datas & set(juntas.columns):
        juntas[coluna] = juntas[coluna].where(juntas[coluna].notna(), pd.NaT)
    return juntas
