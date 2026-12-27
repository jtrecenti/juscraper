"""Tabelas de saída (``pandas``): montar, juntar, coagir colunas de data e limpar o texto.

``coerce_br_date_columns`` é o único conversor aceito em ``src/`` para a coluna
``DD/MM/AAAA`` (ver ``tests/core/test_datas_br.py``). ``coerce_iso_date_columns``
lê a coluna ``AAAA-MM-DD`` sem o ``pd.to_datetime``, que no pandas 2 não
representa data depois de 2262 e a deixa vazia.
"""
from __future__ import annotations

import functools
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime

from juscraper.common.sob_demanda import pd

from ..common.datas import e_data_ausente, ler_data_br, ler_data_e_hora_br, ler_data_e_hora_iso, ler_data_iso
from ..common.texto import normalizar_texto

COLUNA_DE_DATA = re.compile(r"(data|dt)(_[a-z0-9_]+)?")
"""O nome que o juscraper dá à coluna de data (``data``, ``data_*``, ``dt_*``, também ``data_hora*``), em ``fullmatch``.

O nome da API (``dataJulgamento``) não casa. Ver "Datas na saída" no ``CONTRIBUTING.md``.
"""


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
        if col not in df.columns:
            continue
        valores = df[col].tolist()
        # Quase nenhuma tabela traz o marcador: a coluna sem ele fica como está.
        if any(e_data_ausente(valor, marcador) for valor in valores):
            df[col] = pd.Series(
                [None if e_data_ausente(valor, marcador) else valor for valor in valores],
                index=df.index,
                dtype=df[col].dtype,
            )
    return df


def _coagir_coluna(valores: list[object], ler: Callable[[object], date | None]) -> list[object]:
    """Lê cada texto único de ``valores`` uma vez só, devolvendo ``pd.NaT`` fora do formato."""
    cache: dict[str, object] = {}
    lidas: list[object] = []
    for valor in valores:
        if not isinstance(valor, str):
            lidas.append(pd.NaT)
            continue
        lida = cache.get(valor)
        if lida is None:
            data = ler(valor)
            lida = pd.NaT if data is None else data
            cache[valor] = lida
        lidas.append(lida)
    return lidas


def _coagir_datas(df: pd.DataFrame, cols: list[str], ler: Callable[[object], date | None]) -> pd.DataFrame:
    """Troca cada célula das ``cols`` de ``df`` por ``ler(célula)``, com ``NaT`` no lugar de ``None``."""
    if df.empty:
        return df
    for col in cols:
        if col in df.columns:
            df[col] = pd.Series(_coagir_coluna(df[col].tolist(), ler), index=df.index, dtype="object")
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
        com_hora: Lê também o ISO com hora, que fica de fora (:func:`ler_data_iso`;
            com fuso, o dia é o de Brasília); para guardá-la,
            :func:`coerce_iso_date_and_datetime_columns`.

    Returns:
        O próprio ``df``.

    Examples: Exemplo
        >>> coerce_iso_date_columns(df, ["data_julgamento"])
    """
    return _coagir_datas(df, cols, functools.partial(ler_data_iso, com_hora=com_hora))


_LerDataEHora = Callable[[object], tuple[date | None, datetime | None]]


def _dia_e_hora(coluna: pd.Series, ler: _LerDataEHora) -> tuple[pd.Series, pd.Series]:
    """O dia (``object``) e a data com a hora de cada célula, lidos uma vez, com ``NaT`` no lugar de ``None``."""
    cache: dict[str, tuple[object, object]] = {}
    dias: list[object] = []
    horas: list[object] = []
    for valor in coluna.tolist():
        if not isinstance(valor, str):
            dias.append(pd.NaT)
            horas.append(pd.NaT)
            continue
        par = cache.get(valor)
        if par is None:
            dia, hora = ler(valor)
            par = (pd.NaT if dia is None else dia, pd.NaT if hora is None else hora)
            cache[valor] = par
        dias.append(par[0])
        horas.append(par[1])
    # Sem ``dtype``, o pandas escolhe: ``datetime64``, ou ``object`` com o ano que ele não representa.
    return pd.Series(dias, index=coluna.index, dtype="object"), pd.Series(horas, index=coluna.index)


def _coluna_da_hora(col: str) -> str:
    """A ``data_hora*`` de uma coluna de data: ``data`` dá ``data_hora``; ``data_x`` e ``dt_x``, ``data_hora_x``."""
    return "data_hora" + (col.removeprefix("data") if col.startswith("data") else col.removeprefix("dt"))


def _separar_data_e_hora(df: pd.DataFrame, cols: list[str], ler: _LerDataEHora) -> pd.DataFrame:
    """Lê cada coluna ``data*`` ou ``dt_*`` das ``cols``: o dia nela e a data com a hora na ``data_hora*`` ao lado."""
    for col in (col for col in cols if col in df.columns):
        df[col], horas = _dia_e_hora(df[col], ler)
        coluna_da_hora = _coluna_da_hora(col)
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
    """Lê as colunas ``AAAA-MM-DD[THH:MM[:SS[.fff]][fuso]]``: o dia em ``date`` e a data com a hora ao lado.

    Como :func:`coerce_br_date_and_datetime_columns`, com a regra de
    :func:`ler_data_e_hora_iso`: com fuso (``Z``, ``-03:00``), o dia e a hora
    saem no horário de Brasília, sem fuso. A data com a hora vai para a
    ``data_hora*`` (``dt_juntada`` dá ``data_hora_juntada``).

    Args:
        df: DataFrame alvo.
        cols: As colunas ``data*`` com a data e a hora em texto.

    Returns:
        O próprio ``df``.
    """
    return _separar_data_e_hora(df, cols, ler_data_e_hora_iso)


COLUNA_CRUA = re.compile(
    r"html|.+_html|.+_rtf|_raw\w*"  # o HTML, o RTF e o JSON como o portal os manda
    r"|documento_text"  # TJRS: o documento como a API o grava, em texto ou em base64
    # Falcão: HTML com o nome da API
    r"|conteudoDecisao|conteudoDocumento|textoAcordao|textoRecursoRevista|textoSentenca"
    r"|file_path|caminho_\w+|pecas|arquivo"  # caminho no disco do usuário: trocado, não abriria o arquivo
)
"""A coluna, ou a chave de dicionário numa célula, que :func:`limpar_textos` deixa como veio, em ``fullmatch``.

Ver "Texto na saída" no ``CONTRIBUTING.md``.
"""


def _celula_limpa(valor: object) -> object:
    """A célula por :func:`normalizar_texto`, também dentro de listas e dicionários."""
    if isinstance(valor, list):
        return [_celula_limpa(item) for item in valor]
    if isinstance(valor, dict):
        return {chave: item if _e_crua(chave) else _celula_limpa(item) for chave, item in valor.items()}
    return normalizar_texto(valor)


def _e_crua(nome: object) -> bool:
    return isinstance(nome, str) and COLUNA_CRUA.fullmatch(nome) is not None


def limpar_textos(df: pd.DataFrame) -> pd.DataFrame:
    """``df`` com todo texto por :func:`normalizar_texto`, menos o das colunas de :data:`COLUNA_CRUA`.

    A fachada dos raspadores (``core/base.py``) a aplica à tabela de todo
    método público, e nenhum parser precisa lembrar dela. A tabela recebida não
    muda; sem nada a trocar, volta ela mesma.
    """
    limpa = df
    for posicao, nome in enumerate(df.columns):
        coluna = df.iloc[:, posicao]
        de_texto = pd.api.types.is_object_dtype(coluna.dtype) or isinstance(coluna.dtype, pd.StringDtype)
        if not de_texto or _e_crua(nome):
            continue
        valores = coluna.tolist()
        limpos = [_celula_limpa(valor) for valor in valores]
        if limpos != valores:  # o que não é texto é o mesmo objeto, e o ``NaN`` não conta como troca
            limpa = df.copy(deep=False) if limpa is df else limpa
            # Os stubs do pandas não listam ``Series`` em ``isetitem``, que a aceita.
            limpa.isetitem(posicao, pd.Series(limpos, index=df.index, dtype=coluna.dtype))  # type: ignore[arg-type]
    return limpa


def tabela(linhas: list[dict], colunas: Iterable[str]) -> pd.DataFrame:
    """DataFrame das linhas; sem linha, vazio com ``colunas`` (as da busca vazia)."""
    return pd.DataFrame(linhas) if linhas else pd.DataFrame(columns=list(colunas))


def colunas_na_ordem(df: pd.DataFrame, primeiras: Iterable[str], ultimas: Iterable[str] = ()) -> pd.DataFrame:
    """``df`` com as ``primeiras`` na frente e as ``ultimas`` no fim, as que ele tem; as demais ficam como vieram."""
    fim = [coluna for coluna in ultimas if coluna in df.columns]
    inicio = [coluna for coluna in primeiras if coluna in df.columns and coluna not in fim]
    return df[[*inicio, *(coluna for coluna in df.columns if coluna not in {*inicio, *fim}), *fim]]


def juntar_tabelas(tabelas: Iterable[pd.DataFrame], vazia: pd.DataFrame) -> pd.DataFrame:
    """Junta as tabelas com linhas (a vazia mudaria tipo e ordem das colunas); sem nenhuma, devolve ``vazia``."""
    cheias = [tabela for tabela in tabelas if not tabela.empty]
    return pd.concat(cheias, ignore_index=True) if cheias else vazia


def com_tipo_da_decisao(tabela: pd.DataFrame, tipos: Mapping[str, str | None]) -> pd.DataFrame:
    """A tabela com o tipo comum também nas páginas que a pasta de ``retomada`` da 0.7.0 guardou com o rótulo do portal.

    O rótulo delas passa para ``tipo_decisao_portal``, a coluna que as páginas novas já trazem.

    Args:
        tabela: A tabela do ``cjsg``.
        tipos: O valor de ``tipo_decisao`` para cada rótulo do portal; ``None`` quando a página guardada não basta
            para dizê-lo.
    """
    if not tipos or "tipo_decisao" not in tabela.columns:
        return tabela
    atual = tabela["tipo_decisao"]
    antigas = atual.isin(list(tipos))
    if not antigas.any():
        return tabela
    novos = [tipos[valor] if antiga else valor for antiga, valor in zip(antigas, atual, strict=True)]
    rotulos = atual.where(antigas, tabela.get("tipo_decisao_portal"))
    return tabela.assign(
        tipo_decisao=pd.Series(novos, index=tabela.index, dtype=object), tipo_decisao_portal=rotulos.astype(object)
    )


def sem_repetidos(tabela: pd.DataFrame, chave: str | tuple[str, ...]) -> pd.DataFrame:
    """A tabela das janelas sem a linha repetida pela ``chave`` (fica a primeira); sem a coluna, como veio.

    A regra da divisão em janelas do eSAJ, com e sem ``retomada``
    (:func:`~juscraper.utils.janelas.juntar_janelas` e ``_esaj/janelas.py::baixar_janelas``), e
    das passadas do ``cjpg`` do eSAJ. A linha sem a chave (vazia ou ausente)
    fica: sem o identificador, nada diz que ela repete outra, como na
    conferência de páginas (``ConferenciaDePaginas``).

    Com uma tupla, repete a linha igual em todas as colunas dela que a tabela traz: a primeira é o identificador, e
    as outras dizem de que numeração ele é (o ``cd_foro`` do ``cd_acordao``).
    """
    colunas = [chave] if isinstance(chave, str) else list(chave)
    if colunas[0] not in tabela.columns:
        return tabela
    valores = tabela[colunas[0]]
    com_chave = valores.notna() & (valores.astype(str).str.strip() != "")
    repetida = com_chave & tabela.duplicated([coluna for coluna in colunas if coluna in tabela.columns])
    return tabela[~repetida].reset_index(drop=True)
