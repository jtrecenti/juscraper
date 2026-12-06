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


def _inteiro_com_nulo(um: pa.DataType, outro: pa.DataType) -> bool:
    """Inteiro de um lado e ``null`` do outro: juntos em Arrow, o pandas leria a coluna como ``float``.

    Separados, a coluna volta ``object``, com os inteiros e o ``None``, como
    no parse (o código do TSE, ``[123, None]``).
    """
    return any(pa.types.is_null(a) and pa.types.is_integer(b) for a, b in ((um, outro), (outro, um)))


def _em_json(schema: pa.Schema) -> bytes | None:
    """As colunas que a tabela gravou em JSON (:data:`COLUNAS_JSON`), como estão nos metadados."""
    return (schema.metadata or {}).get(COLUNAS_JSON)


def _unificar(grupo: pa.Schema, outra: pa.Schema) -> pa.Schema | None:
    """O schema do grupo com a ``outra`` tabela, se ela se junta a ele em Arrow; ``None`` se não.

    Junta-se a tabela com as mesmas colunas, na mesma ordem e com as mesmas
    colunas em JSON (:data:`COLUNAS_JSON`), cujos tipos só diferem onde um
    dos dois é nulo. A tabela de um item (uma linha) grava como ``null`` a
    coluna em que ele não tem valor; sem essa tolerância, cada troca entre o
    item lido e o que falhou abriria um grupo, convertido à parte.
    """
    if grupo.names != outra.names:
        return None
    if _em_json(grupo) != _em_json(outra):
        return None
    if any(_inteiro_com_nulo(a.type, b.type) for a, b in zip(grupo, outra, strict=True)):
        return None
    try:
        return pa.unify_schemas([grupo, outra], promote_options="default")
    except (pa.ArrowInvalid, pa.ArrowTypeError):
        return None


def _grupos(pasta: Path, arquivos: Iterable[str]) -> list[list[pa.Table]]:
    """As tabelas dos ``arquivos``, em grupos de tabelas seguidas que se juntam em Arrow (:func:`_unificar`)."""
    grupos: list[list[pa.Table]] = []
    schema: pa.Schema | None = None  # o do último grupo; muda só quando um item nulo se junta a ele
    for arquivo in arquivos:
        lida = pq.read_table(pasta / arquivo)
        # O ``==`` do Arrow ignora os metadados: a página com a coluna em JSON e a de texto puro seriam iguais.
        igual = schema is not None and schema == lida.schema and _em_json(schema) == _em_json(lida.schema)
        unificado = None if schema is None else (schema if igual else _unificar(schema, lida.schema))
        if unificado is None:
            grupos.append([lida])
            schema = lida.schema
        else:
            grupos[-1].append(lida)
            schema = unificado
    return grupos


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

    grupos = _grupos(pasta, arquivos)
    if not grupos:
        return vazia()
    concatenadas = [pa.concat_tables(grupo, promote_options="default") for grupo in grupos]
    tabelas = [_para_pandas(tabela) for tabela in concatenadas]
    juntas = juntar_tabelas(tabelas, tabelas[0])
    # O ``date32`` volta ``None`` onde o parse tinha ``NaT``, e a página sem a coluna, ``nan``: os dois viram ``NaT``.
    datas = {campo.name for tabela in concatenadas for campo in tabela.schema if pa.types.is_date(campo.type)}
    for coluna in datas & set(juntas.columns):
        juntas[coluna] = juntas[coluna].where(juntas[coluna].notna(), pd.NaT)
    return juntas
