"""A data sai em ``date``, e a com hora, em ``datetime``, nunca em texto ("Datas na saída" do CONTRIBUTING).

Em texto, a data ordena pelo dia, o recorte por período devolve linhas erradas e
a junção com outros tribunais falha sem erro (#12, #1272). E cada nome tem um
tipo só em toda a biblioteca: ``date`` e ``datetime`` não se comparam.

- :func:`test_datas_saem_no_tipo_do_nome`: guarda. O parser de todo endpoint de
  :data:`tests.schemas._output_columns.LEITURAS` roda sobre todos os samples, e
  toda célula de coluna de data (``data``, ``data_*``, ``dt_*``, também nas
  tabelas aninhadas, como ``movimentacoes[].data``) é ``date``, e toda de
  ``data_hora*``, ``datetime``. A coluna de outro nome que o Output declara
  ``date`` ou ``datetime`` (``hora_inicio`` do STM) segue o Output. Os campos
  brutos que a API repassa com o nome dela (``dataJulgamento``, ``_raw``), e o
  que vem dentro deles, ficam de fora.
- :func:`test_outputs_declaram_datas_pelo_nome`: o campo ``data*`` de todo
  Output é ``date | None``, e o ``data_hora*``, ``datetime | None``, também nos
  endpoints sem sample.
- :data:`DATAS_FORA_DO_TIPO`: a coluna que fica fora do tipo, com o motivo. A
  lista só diminui: a entrada cujos samples já saem no tipo reprova.
- :func:`test_data_em_texto_sai_pelo_conversor_do_formato`: nenhum módulo de
  ``src`` lê data com ``pd.to_datetime``, que no pandas 2 esvazia a data depois
  de 2262 e infere o formato; o conversor é o do formato (``ler_data_*`` e
  ``coerce_*_date_columns``). :data:`PD_TO_DATETIME_PERMITIDO` traz o uso que
  não lê texto, com o motivo, e também só diminui.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from typing import get_args

import pandas as pd
import pytest

from tests._tooling import exigir_sem_sobra
from tests.schemas._output_columns import CASOS, LEITURAS, celulas, resultados_lidos
from tests.schemas._registro import OUTPUT_SCHEMAS, resolve

#: O nome da coluna de data que o juscraper dá; o nome da API (``dataJulgamento``) não casa.
COLUNA_DE_DATA = re.compile(r"(data|dt)(_[a-z0-9_]+)?")
#: O nome da coluna de data com hora, que sai em ``datetime``.
COLUNA_DE_DATA_E_HORA = re.compile(r"data_hora(_[a-z0-9_]+)?")
#: Cada parte do caminho com o nome que o juscraper dá; o bloco bruto da API (``_raw``, ``jurisprudenciaEmFoco``)
#: fica de fora, com o que tiver dentro.
_NOME_DO_JUSCRAPER = re.compile(r"[a-z][a-z0-9_]*")

#: ``(tribunal, endpoint, coluna)`` que fica fora do tipo, com o motivo.
DATAS_FORA_DO_TIPO: dict[tuple[str, str, str], str] = {
    # Medido nos samples de 23/12/2026: 18 de 174 datas são intervalos.
    ("stm", "listar_processos", "data_crime"): "texto livre do portal, com intervalo ('08/01/2010 a 08/01/2010')",
}

#: Módulo de ``src/juscraper`` que chama ``pd.to_datetime``, com o motivo; nenhum deles lê data em texto.
PD_TO_DATETIME_PERMITIDO: dict[str, str] = {
    "courts/stm/listar_sessoes_parse.py": "passa a datetime64 os datetime que ler_data_hora_br já leu",
}

_SRC = Path(__file__).resolve().parents[1] / "src" / "juscraper"


def _tipo_do_nome(nome: str) -> type | None:
    """``datetime`` para ``data_hora*``, ``date`` para as demais colunas de data, ``None`` fora delas."""
    if COLUNA_DE_DATA_E_HORA.fullmatch(nome):
        return datetime
    return date if COLUNA_DE_DATA.fullmatch(nome) else None


def _tipo_declarado(anotacao: object) -> type | None:
    """``datetime`` ou ``date``, o que a anotação do campo do Output admite; ``None`` sem nenhum dos dois."""
    tipos = set(get_args(anotacao)) or {anotacao}
    return datetime if datetime in tipos else date if date in tipos else None


def _fora_do_tipo(valor: object, tipo: type) -> bool:
    """A célula cheia que não é do ``tipo``: texto, ou ``datetime`` onde vai ``date`` e vice-versa."""
    if isinstance(valor, str):
        return bool(valor.strip())
    if valor is None or valor is pd.NaT or (isinstance(valor, float) and math.isnan(valor)):
        return False
    if tipo is datetime:
        return not isinstance(valor, datetime)
    return not isinstance(valor, date) or isinstance(valor, datetime)


def _datas_fora_do_tipo(tribunal: str, endpoint: str) -> Iterator[tuple[str, str, object]]:
    """``(arquivo, coluna, valor)`` de cada célula de data fora do tipo nos samples do endpoint."""
    campos = resolve(*OUTPUT_SCHEMAS[(tribunal, endpoint)]).model_fields
    for arquivo, resultado in resultados_lidos(tribunal, endpoint).items():
        for coluna, valor in celulas(resultado):
            partes = coluna.replace("[]", "").split(".")
            if not all(_NOME_DO_JUSCRAPER.fullmatch(parte) for parte in partes):
                continue
            tipo = _tipo_do_nome(partes[-1])
            if tipo is None and coluna in campos:  # só a coluna do topo é campo do Output
                tipo = _tipo_declarado(campos[coluna].annotation)
            if tipo is not None and _fora_do_tipo(valor, tipo):
                yield arquivo, coluna, valor


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_datas_saem_no_tipo_do_nome(tribunal, endpoint):
    achados = sorted(
        f"{coluna} = {valor!r} ({arquivo})"
        for arquivo, coluna, valor in _datas_fora_do_tipo(tribunal, endpoint)
        if (tribunal, endpoint, coluna) not in DATAS_FORA_DO_TIPO
    )
    assert not achados, (
        f"{tribunal}.{endpoint} entrega data fora do tipo: 'data*' sai em date, 'data_hora*' em datetime. "
        f"Converta no parser com o conversor do formato (coerce_br_date_columns, coerce_iso_date_columns, "
        f"coerce_*_datetime_columns; ver 'Datas na saída' do CONTRIBUTING) ou ponha a coluna em "
        f"DATAS_FORA_DO_TIPO com o motivo: {achados[:5]}"
    )


def test_outputs_declaram_datas_pelo_nome():
    erradas = sorted(
        f"{tribunal}.{endpoint}.{nome}: {campo.annotation} (esperado {tipo.__name__} | None)"
        for (tribunal, endpoint), schema in OUTPUT_SCHEMAS.items()
        for nome, campo in resolve(*schema).model_fields.items()
        if (tipo := _tipo_do_nome(nome)) is not None
        and (tribunal, endpoint, nome) not in DATAS_FORA_DO_TIPO
        and set(get_args(campo.annotation)) != {tipo, type(None)}
    )
    assert not erradas, f"Output com campo de data fora do tipo do nome: {erradas}"


def test_datas_fora_do_tipo_ainda_casam_com_os_samples():
    """A coluna de :data:`DATAS_FORA_DO_TIPO` cujos samples já saem no tipo sai da lista."""
    endpoints = {(tribunal, endpoint) for tribunal, endpoint, _ in DATAS_FORA_DO_TIPO}
    fora = {
        (tribunal, endpoint, coluna)
        for tribunal, endpoint in endpoints & set(LEITURAS)
        for _, coluna, _ in _datas_fora_do_tipo(tribunal, endpoint)
    }
    exigir_sem_sobra("DATAS_FORA_DO_TIPO", DATAS_FORA_DO_TIPO, fora)


def test_data_em_texto_sai_pelo_conversor_do_formato():
    usos = {
        caminho.relative_to(_SRC).as_posix()
        for caminho in _SRC.rglob("*.py")
        if "to_datetime(" in caminho.read_text(encoding="utf-8")
    }
    novos = sorted(usos - set(PD_TO_DATETIME_PERMITIDO))
    assert not novos, (
        "pd.to_datetime em src: leia a data com o conversor do formato (ler_data_br, ler_data_iso, "
        f"coerce_br_date_columns, coerce_iso_date_columns e os de data e hora): {novos}"
    )
    exigir_sem_sobra("PD_TO_DATETIME_PERMITIDO", PD_TO_DATETIME_PERMITIDO, usos)
