"""Leitura das células de um arquivo ``.xlsx``, sem depender do ``openpyxl``.

O ``.xlsx`` é um zip de XML. Só os valores interessam aqui: a formatação, as
fórmulas e as células mescladas ficam de fora. A data sai como o número que o
Excel grava, e :func:`data_do_serial` a converte: quem lê sabe que colunas são
de data. ``tests/core/test_planilha.py`` confere a leitura contra o ``openpyxl``.
"""
from __future__ import annotations

import io
import re
import zipfile
import zlib
from collections.abc import Iterator
from datetime import datetime, timedelta

from juscraper.common.sob_demanda import lxml_etree

Celula = str | int | float | bool | None
"""O valor de uma célula; a vazia é ``None``."""

INICIO_DO_ZIP = b"PK\x03\x04"
"""O cabeçalho com que todo ``.xlsx`` começa."""

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_NS_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
# O dia zero do Excel: conta o 29/02/1900, que não existiu, e por isso não é 31/12/1899.
_DIA_ZERO = datetime.fromisoformat("1899-12-30")


def data_do_serial(serial: float) -> datetime:
    """A data e a hora do número com que o Excel as grava (dias desde 30/12/1899), sem fuso.

    Examples: Exemplo
        >>> data_do_serial(46365.125)
        datetime.datetime(2026, 12, 9, 3, 0)
    """
    return _DIA_ZERO + timedelta(seconds=round(serial * 86400))


def ler_xlsx(conteudo: bytes) -> dict[str, list[list[Celula]]]:
    """As linhas de cada aba, pelo nome dela, na ordem do arquivo.

    A célula fica na posição da coluna dela, e a linha acaba na última célula
    gravada: linhas da mesma aba podem ter comprimentos diferentes. A linha que o
    arquivo pula não sai.

    Raises:
        ValueError: ``conteudo`` não é um ``.xlsx``, ou está cortado ou corrompido.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as arquivo:
            textos = _textos_compartilhados(arquivo)
            return {nome: list(_linhas(arquivo, caminho, textos)) for nome, caminho in _abas(arquivo)}
    except (zipfile.BadZipFile, zlib.error, EOFError, LookupError, lxml_etree.XMLSyntaxError) as erro:
        raise ValueError(f"não é uma planilha .xlsx inteira ({type(erro).__name__}: {erro})") from erro


def _raiz(arquivo: zipfile.ZipFile, caminho: str) -> lxml_etree._Element:
    return lxml_etree.fromstring(arquivo.read(caminho), lxml_etree.XMLParser(resolve_entities=False))


def _abas(arquivo: zipfile.ZipFile) -> Iterator[tuple[str, str]]:
    """O nome e o caminho no zip de cada aba."""
    alvos = {rel.get("Id"): rel.get("Target", "") for rel in _raiz(arquivo, "xl/_rels/workbook.xml.rels")}
    for aba in _raiz(arquivo, "xl/workbook.xml").iter(f"{_NS}sheet"):
        alvo = alvos[aba.get(f"{_NS_REL}id")]
        yield aba.get("name", ""), alvo.removeprefix("/") if alvo.startswith("/") else f"xl/{alvo}"


def _texto(no: lxml_etree._Element) -> str:
    """O texto de um ``<si>`` ou ``<is>``, sem a anotação fonética (``<rPh>``)."""
    foneticos = {t for anotacao in no.iter(f"{_NS}rPh") for t in anotacao}
    return "".join(t.text or "" for t in no.iter(f"{_NS}t") if t not in foneticos)


def _textos_compartilhados(arquivo: zipfile.ZipFile) -> list[str]:
    caminho = "xl/sharedStrings.xml"
    if caminho not in arquivo.namelist():
        return []
    return [_texto(si) for si in _raiz(arquivo, caminho).iter(f"{_NS}si")]


def _linhas(arquivo: zipfile.ZipFile, caminho: str, textos: list[str]) -> Iterator[list[Celula]]:
    """As linhas da aba, lidas aos poucos: o XML da planilha dos informativos passa de 60 MB."""
    with zipfile.ZipFile.open(arquivo, caminho, mode="r") as xml:
        for _evento, linha in lxml_etree.iterparse(xml, tag=f"{_NS}row", resolve_entities=False, huge_tree=True):
            celulas: list[Celula] = []
            for celula in linha.iter(f"{_NS}c"):
                coluna = _indice_da_coluna(celula.get("r"), len(celulas))
                celulas.extend([None] * (coluna - len(celulas)))
                celulas.append(_valor(celula, textos))
            yield celulas
            linha.clear()  # libera as células já lidas; a linha vazia que sobra pesa pouco


def _indice_da_coluna(referencia: str | None, seguinte: int) -> int:
    """``"C7"`` é a coluna 2; a célula sem referência é a ``seguinte``."""
    letras = re.match(r"[A-Z]+", referencia or "")
    if letras is None:
        return seguinte
    indice = 0
    for letra in letras.group():
        indice = indice * 26 + ord(letra) - ord("A") + 1
    return indice - 1


def _valor(celula: lxml_etree._Element, textos: list[str]) -> Celula:
    tipo = celula.get("t", "n")
    if tipo == "inlineStr":
        no = celula.find(f"{_NS}is")
        return _texto(no) if no is not None else None
    bruto = celula.findtext(f"{_NS}v")
    if not bruto or tipo == "e":  # ``e`` é a célula com erro (#N/D)
        return None
    if tipo == "s":
        return textos[int(bruto)]
    if tipo == "b":
        return bruto == "1"
    if tipo != "n":
        return bruto
    return int(bruto) if bruto.removeprefix("-").isdecimal() else float(bruto)
