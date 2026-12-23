"""Tabelas de saída (``pandas``): montar, juntar e coagir colunas de data e de texto.

``coerce_br_date_columns`` é o único conversor aceito em ``src/`` para a coluna
``DD/MM/AAAA`` (ver ``tests/core/test_datas_br.py``). ``coerce_iso_date_columns``
lê a coluna ``AAAA-MM-DD`` sem o ``pd.to_datetime``, que no pandas 2 não
representa data depois de 2262 e a deixa vazia.
"""
from __future__ import annotations

import functools
from collections.abc import Callable, Iterable
from datetime import date, datetime

import pandas as pd

from ..common.datas import e_data_ausente, ler_data_br, ler_data_e_hora_br, ler_data_e_hora_iso, ler_data_iso
from ..common.texto import normalizar_texto


def coerce_date_columns(
    df: pd.DataFrame,
    cols: list[str],
    *,
    date_format: str | None = None,
) -> pd.DataFrame:
    """Coage colunas para ``date`` via ``pd.to_datetime(..., errors="coerce").dt.date``.

    Mutação **in-place** + retorno; colunas ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: Nomes de coluna candidatas a normalizar.
        date_format: Formato repassado a ``pd.to_datetime`` (``"ISO8601"``,
            ``"%Y-%m-%d"``); ``None`` deixa o pandas inferir. Para ``DD/MM/AAAA``,
            use :func:`coerce_br_date_columns`.

    Returns:
        O próprio ``df``.

    Examples: Exemplo
        >>> coerce_date_columns(df, ["data_julgamento"], date_format="%Y-%m-%d")
    """
    if df.empty:
        return df
    for col in cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], format=date_format, errors="coerce").dt.date
    return df


def esvaziar_data_ausente(df: pd.DataFrame, cols: list[str], marcador: date) -> pd.DataFrame:
    """Troca por ``None`` a data com que o backend grava a que falta.

    Um "zero" do sistema, como 01/01/1970 ou 30/12/1899; aplicada antes da
    conversão das colunas. O marcador sai vazio, igual à célula que veio sem
    data, e ``DATA_AUSENTE`` do ``parse.py`` do tribunal traz a medição dele.
    Mutação in-place + retorno; colunas ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: Colunas de data a conferir.
        marcador: A data que o backend grava no lugar da que falta.

    Returns:
        O próprio ``df``.
    """
    for col in cols:
        if col in df.columns:
            df[col] = df[col].map(lambda valor: None if e_data_ausente(valor, marcador) else valor)
    return df


def _coagir_datas(df: pd.DataFrame, cols: list[str], ler: Callable[[object], date | None]) -> pd.DataFrame:
    """Troca cada célula das ``cols`` de ``df`` por ``ler(célula)``, com ``NaT`` no lugar de ``None``."""
    if df.empty:
        return df
    for col in cols:
        if col in df.columns:
            lidas = [pd.NaT if (lida := ler(valor)) is None else lida for valor in df[col]]
            df[col] = pd.Series(lidas, index=df.index, dtype="object")
    return df


def coerce_br_date_columns(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Coage colunas ``DD/MM/AAAA`` para ``date`` com a regra estrita de :func:`ler_data_br`.

    O texto fora do formato estrito vira ``NaT``. Mutação in-place + retorno;
    colunas ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: Nomes de coluna candidatas a normalizar.

    Returns:
        O próprio ``df``.
    """
    return _coagir_datas(df, cols, ler_data_br)


def coerce_iso_date_columns(df: pd.DataFrame, cols: list[str], *, com_hora: bool = False) -> pd.DataFrame:
    """Coage colunas ``AAAA-MM-DD`` para ``date`` com a regra estrita de :func:`ler_data_iso`.

    O texto fora do formato estrito, ou a data que não existe, vira ``NaT``. A
    data de ano improvável que o portal grava (8201) sai como veio, em qualquer
    versão do pandas, e o lote com fusos misturados não levanta, como no
    ``pd.to_datetime``. Mutação in-place + retorno; colunas ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: Nomes de coluna candidatas a normalizar.
        com_hora: Lê também o ISO com hora, que fica de fora (:func:`ler_data_iso`);
            para guardá-la, :func:`coerce_iso_date_and_datetime_columns`.

    Returns:
        O próprio ``df``.

    Examples: Exemplo
        >>> coerce_iso_date_columns(df, ["data_julgamento"])
    """
    return _coagir_datas(df, cols, functools.partial(ler_data_iso, com_hora=com_hora))


_LerDataEHora = Callable[[object], tuple[date | None, datetime | None]]


def _dia_e_hora(coluna: pd.Series, ler: _LerDataEHora) -> tuple[pd.Series, pd.Series]:
    """O dia (``object``) e a data com a hora de cada célula, lidos uma vez, com ``NaT`` no lugar de ``None``."""
    lidas = [ler(valor) for valor in coluna]
    dias = [pd.NaT if dia is None else dia for dia, _ in lidas]
    horas = [pd.NaT if hora is None else hora for _, hora in lidas]
    # Sem ``dtype``, o pandas escolhe: ``datetime64``, ou ``object`` com o ano que ele não representa.
    return pd.Series(dias, index=coluna.index, dtype="object"), pd.Series(horas, index=coluna.index)


def _separar_data_e_hora(df: pd.DataFrame, cols: list[str], ler: _LerDataEHora) -> pd.DataFrame:
    """Lê cada coluna ``data*`` das ``cols``: o dia nela e a data com a hora na ``data_hora*`` ao lado."""
    for col in (col for col in cols if col in df.columns):
        df[col], horas = _dia_e_hora(df[col], ler)
        coluna_da_hora = "data_hora" + col.removeprefix("data")
        if coluna_da_hora in df.columns:
            df[coluna_da_hora] = horas
        else:
            df.insert(list(df.columns).index(col) + 1, coluna_da_hora, horas)
    return df


def coerce_br_date_and_datetime_columns(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Lê as colunas ``DD/MM/AAAA[ HH:MM[:SS]]``: o dia em ``date`` e a data com a hora na ``data_hora*`` ao lado.

    ``data_autuacao`` dá ``data_hora_autuacao``, e ``data``, ``data_hora``,
    criada logo depois se faltar. A regra é a de :func:`ler_data_e_hora_br`: a
    hora fica como o portal a mostra, sem fuso, e ``NaT`` onde ela falta ou o
    texto sai do formato. Mutação in-place + retorno; colunas ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: As colunas ``data*`` com a data e a hora em texto.

    Returns:
        O próprio ``df``.
    """
    return _separar_data_e_hora(df, cols, ler_data_e_hora_br)


def coerce_iso_date_and_datetime_columns(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Lê as colunas ``AAAA-MM-DD[THH:MM[:SS[.fff]]]``: o dia em ``date`` e a data com a hora na ``data_hora*`` ao lado.

    Como :func:`coerce_br_date_and_datetime_columns`, com a regra de
    :func:`ler_data_e_hora_iso`: a hora com fuso fica de fora (``NaT``).

    Args:
        df: DataFrame alvo.
        cols: As colunas ``data*`` com a data e a hora em texto.

    Returns:
        O próprio ``df``.
    """
    return _separar_data_e_hora(df, cols, ler_data_e_hora_iso)


def normalizar_colunas_texto(df: pd.DataFrame, colunas: Iterable[str]) -> pd.DataFrame:
    """Aplica :func:`normalizar_texto` às ``colunas`` de ``df``; mutação in-place + retorno, ausentes ignoradas."""
    for coluna in colunas:
        if coluna in df.columns:
            df[coluna] = df[coluna].map(normalizar_texto)
    return df


def tabela(linhas: list[dict], colunas: Iterable[str]) -> pd.DataFrame:
    """DataFrame das linhas; sem linha, vazio com ``colunas`` (as da busca vazia)."""
    return pd.DataFrame(linhas) if linhas else pd.DataFrame(columns=list(colunas))


def juntar_tabelas(tabelas: Iterable[pd.DataFrame], vazia: pd.DataFrame) -> pd.DataFrame:
    """Junta as tabelas com linhas (a vazia mudaria tipo e ordem das colunas); sem nenhuma, devolve ``vazia``."""
    cheias = [tabela for tabela in tabelas if not tabela.empty]
    return pd.concat(cheias, ignore_index=True) if cheias else vazia


def sem_repetidos(tabela: pd.DataFrame, chave: str) -> pd.DataFrame:
    """A tabela das janelas sem a linha repetida pela ``chave`` (fica a primeira); sem a coluna, como veio.

    A regra da divisão em janelas do eSAJ, com e sem ``retomada``
    (:func:`~juscraper.utils.janelas.juntar_janelas` e ``_esaj/janelas.py::baixar_janelas``), e
    das passadas do ``cjpg`` do eSAJ. A linha sem a chave (vazia ou ausente)
    fica: sem o identificador, nada diz que ela repete outra, como na
    conferência de páginas (``ConferenciaDePaginas``).
    """
    if chave not in tabela.columns:
        return tabela
    valores = tabela[chave]
    com_chave = valores.notna() & (valores.astype(str).str.strip() != "")
    repetida = com_chave & valores.where(com_chave).duplicated(keep="first")
    return tabela[~repetida].reset_index(drop=True)
