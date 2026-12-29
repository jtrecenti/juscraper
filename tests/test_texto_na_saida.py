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
import io
import json
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from juscraper.core.base import _normalizar_saida
from juscraper.core.html import decodificar_html
from juscraper.core.planilha import INICIO_DO_ZIP
from juscraper.core.tabelas import _e_crua
from tests.schemas._output_columns import CASOS, TESTS, celulas, resultados_lidos, tabelas_do_resultado

#: Entre duas palavras em minúsculas, para não tocar em número, rótulo, código nem marcação.
_ENTRE_PALAVRAS = re.compile(r"(?<=[a-zà-ú]{3}) (?=[a-zà-ú]{3})")
#: O texto entre tags, menos o da contagem ("nenhum resultado", "N documentos encontrados"): trocado, o parser
#: não reconheceria a página.
_TEXTO_DO_HTML = re.compile(r">(?![^<>{}]*(?i:resultado|encontrados))[^<>{}]*<")

#: O sample é um ZIP, que a troca no arquivo estragaria; o travessão dele já vem em C1, e a guarda acima o cobre.
_SEM_TROCA = {("cnj", "listar_justica_em_numeros"), ("cnj", "listar_indicadores")}


#: Endpoints sem texto livre: o parser só tira do arquivo números, siglas e rótulos fixos, que acha pelo texto.
_SEM_TROCA = {("stf", "listar_estatisticas")}


def _saida(resultado: Any) -> dict[str, pd.DataFrame]:
    """As tabelas do parser como o usuário as recebe, pela fachada."""
    tabelas = _normalizar_saida(tabelas_do_resultado(resultado))
    assert isinstance(tabelas, dict)
    return tabelas


def _crua(caminho: str) -> bool:
    return any(_e_crua(parte) for parte in caminho.replace("[]", "").split("."))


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
    if "</" in texto and texto.lstrip()[:1] not in {"{", "["}:
        return _TEXTO_DO_HTML.sub(lambda trecho: _ENTRE_PALAVRAS.sub(troca, trecho.group()), texto)
    with contextlib.suppress(ValueError):  # o texto que não é JSON
        return json.dumps(_com_troca(json.loads(texto), troca, Path()))
    # Também nas pontas do texto corrido: para o ``str.strip``, o ``\x85`` é espaço.
    trocado = _ENTRE_PALAVRAS.sub(troca, texto)
    return trocado if trocado == texto else f"{troca[1:-1]}{trocado}{troca[1:-1]}"


def _arquivo_com_troca(arquivo: Path, troca: str, pasta: Path) -> Path:
    copia = pasta / arquivo.parent.name / arquivo.name  # o eSAJ lê o número do processo no nome da pasta
    copia.parent.mkdir(parents=True, exist_ok=True)
    copia.write_text(_texto_com_troca(decodificar_html(arquivo.read_bytes()), troca), encoding="utf-8")
    return copia


def _planilha_com_troca(conteudo: bytes, troca: str) -> bytes:
    """O ``.xlsx`` com a troca no texto das células, menos na primeira linha, a dos nomes das colunas."""
    saida = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(conteudo)) as origem, zipfile.ZipFile(saida, "w") as copia:
        for nome in origem.namelist():
            xml = origem.read(nome)
            if nome.startswith("xl/worksheets/sheet"):
                cabecalho, fim, linhas = xml.decode("utf-8").partition("</row>")
                xml = f"{cabecalho}{fim}{_texto_com_troca(linhas, troca)}".encode()
            copia.writestr(nome, xml)
    return saida.getvalue()


def _com_troca(entrada: Any, troca: str, pasta: Path) -> Any:
    """A entrada do parser com cada texto por :func:`_texto_com_troca`; o arquivo vai trocado para a ``pasta``."""
    if isinstance(entrada, (str, Path)) and str(entrada).startswith(str(TESTS)):
        return type(entrada)(_arquivo_com_troca(Path(entrada), troca, pasta))
    if isinstance(entrada, bytes) and entrada.startswith(INICIO_DO_ZIP):
        return _planilha_com_troca(entrada, troca)
    if isinstance(entrada, (str, bytes)):
        return _texto_com_troca(decodificar_html(entrada), troca)
    if isinstance(entrada, dict):
        return {chave: _com_troca(valor, troca, pasta) for chave, valor in entrada.items()}
    if isinstance(entrada, (list, tuple)):
        itens = [_com_troca(item, troca, pasta) for item in entrada]
        return type(entrada)(*itens) if hasattr(entrada, "_replace") else type(entrada)(itens)  # NamedTuple
    return entrada


@pytest.mark.parametrize(("tribunal", "endpoint"), [caso for caso in CASOS if caso.values not in _SEM_TROCA])
def test_controle_c1_sai_como_o_caractere_do_windows_1252(tribunal, endpoint, tmp_path):
    com_c1, com_caractere = (
        resultados_lidos(tribunal, endpoint, trocar=functools.partial(_com_troca, troca=troca, pasta=tmp_path / nome))
        for nome, troca in (("c1", " \x96 \x85 "), ("caractere", " – … "))
    )
    for arquivo, resultado in com_c1.items():
        esperadas = celulas(_saida(com_caractere[arquivo]))
        for (coluna, valor), (_, esperado) in zip(celulas(_saida(resultado)), esperadas, strict=True):
            if isinstance(esperado, str) and not _crua(coluna):
                assert valor == esperado, f"{arquivo}: {coluna}"
