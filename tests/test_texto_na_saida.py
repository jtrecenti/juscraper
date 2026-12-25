r"""O texto sai sem caracteres invisíveis em toda coluna ("Texto na saída" do CONTRIBUTING).

O travessão que sai como ``\x96`` e o espaço que sai como ``\xa0`` não aparecem
na tela, e a busca por palavra falha sem aviso.

- :func:`test_nenhum_caractere_invisivel_sai`: a tabela de todo endpoint de
  :data:`tests.schemas._output_columns.LEITURAS`, sobre todos os samples e pela
  fachada dos raspadores, não traz caractere de controle nem de formatação
  (categorias ``Cc`` e ``Cf`` do Unicode, menos ``\t`` e ``\n``) nem ``\xa0``.
- :func:`test_controle_c1_sai_como_o_caractere_do_windows_1252`: o controle C1
  posto nos textos dos samples dá a mesma tabela que o caractere que ele
  representa. Pega o parser que separa ou apara o texto antes da tradução: para
  o ``str.split``, o ``\x85`` ("…") é espaço, e some.

As colunas de :data:`~juscraper.core.tabelas.COLUNA_CRUA` ficam fora das duas.
"""
from __future__ import annotations

import contextlib
import functools
import json
import re
import unicodedata
from typing import Any

import pandas as pd
import pytest

from juscraper.core.base import _normalizar_saida
from juscraper.core.tabelas import COLUNA_CRUA
from tests.schemas._output_columns import CASOS, celulas, resultados_lidos, tabelas_do_resultado

#: Entre duas palavras em minúsculas, para não tocar em número, rótulo, código nem marcação.
_ENTRE_PALAVRAS = re.compile(r"(?<=[a-zà-ú]{3}) (?=[a-zà-ú]{3})")
_TEXTO_DO_HTML = re.compile(r">[^<>{}]*<")


def _saida(resultado: Any) -> dict[str, pd.DataFrame]:
    """As tabelas do parser como o usuário as recebe, pela fachada."""
    tabelas = _normalizar_saida(tabelas_do_resultado(resultado))
    assert isinstance(tabelas, dict)
    return tabelas


def _crua(caminho: str) -> bool:
    return any(COLUNA_CRUA.fullmatch(parte) for parte in caminho.replace("[]", "").split("."))


def _invisivel(texto: str) -> bool:
    return "\xa0" in texto or any(c not in "\t\n" and unicodedata.category(c) in {"Cc", "Cf"} for c in texto)


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_nenhum_caractere_invisivel_sai(tribunal, endpoint):
    achados = sorted(
        f"{coluna} ({arquivo})"
        for arquivo, resultado in resultados_lidos(tribunal, endpoint).items()
        for coluna, valor in celulas(_saida(resultado))
        if isinstance(valor, str) and not _crua(coluna) and _invisivel(valor)
    )
    assert not achados, (
        f"{tribunal}.{endpoint} entrega caractere invisível: {achados[:5]}. Se o caractere é novo, ele entra em "
        "normalizar_texto (ver 'Texto na saída' do CONTRIBUTING)."
    )


def _texto_com_troca(texto: str, troca: str) -> str:
    """O texto com a ``troca`` entre as palavras: no JSON, em cada valor; no HTML, só fora das tags."""
    if texto.lstrip()[:1] == "<":
        return _TEXTO_DO_HTML.sub(lambda trecho: _ENTRE_PALAVRAS.sub(troca, trecho.group()), texto)
    with contextlib.suppress(ValueError):  # o texto que não é JSON
        return json.dumps(_com_troca(json.loads(texto), troca))
    return _ENTRE_PALAVRAS.sub(troca, texto)


def _com_troca(entrada: Any, troca: str) -> Any:
    """A entrada do parser com cada texto por :func:`_texto_com_troca`; o caminho do arquivo fica."""
    if isinstance(entrada, str):
        return _texto_com_troca(entrada, troca)
    if isinstance(entrada, dict):
        return {chave: _com_troca(valor, troca) for chave, valor in entrada.items()}
    if isinstance(entrada, (list, tuple)):
        itens = [_com_troca(item, troca) for item in entrada]
        return type(entrada)(*itens) if hasattr(entrada, "_replace") else type(entrada)(itens)  # NamedTuple
    return entrada


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_controle_c1_sai_como_o_caractere_do_windows_1252(tribunal, endpoint):
    com_c1, com_caractere = (
        resultados_lidos(tribunal, endpoint, trocar=functools.partial(_com_troca, troca=troca))
        for troca in (" \x96 \x85 ", " – … ")
    )
    for arquivo, resultado in com_c1.items():
        esperadas = celulas(_saida(com_caractere[arquivo]))
        for (coluna, valor), (_, esperado) in zip(celulas(_saida(resultado)), esperadas, strict=True):
            if isinstance(esperado, str) and not _crua(coluna):
                assert valor == esperado, f"{arquivo}: {coluna}"
