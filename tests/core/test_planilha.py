"""A leitura do ``.xlsx`` do juscraper, conferida contra a do ``openpyxl``."""
from __future__ import annotations

import io
import zipfile
from collections.abc import Sequence
from datetime import datetime
from importlib import import_module
from typing import Any

import pytest

from juscraper.core.planilha import data_do_serial, ler_xlsx
from tests._helpers import load_sample_bytes

openpyxl = import_module("openpyxl")


def _planilha(linhas: Sequence[Sequence[object]]) -> bytes:
    livro = openpyxl.Workbook()
    for linha in linhas:
        livro.active.append(linha)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def _pelo_openpyxl(conteudo: bytes) -> dict[str, list[list[object]]]:
    livro = openpyxl.load_workbook(io.BytesIO(conteudo), read_only=True)
    return {aba.title: [list(linha) for linha in aba.iter_rows(values_only=True)] for aba in livro}


def _valores(conteudo: bytes) -> list[list[list[Any]]]:
    return [[list(linha) for linha in linhas] for linhas in ler_xlsx(conteudo).values()]


def _sem_vazias(linhas: Sequence[Sequence[Any]]) -> list[Sequence[Any]]:
    """As linhas sem as células vazias do fim e sem as linhas vazias, que as duas leituras contam diferente."""
    cortadas = []
    for linha in linhas:
        fim = max((posicao for posicao, valor in enumerate(linha, start=1) if valor is not None), default=0)
        if fim:
            cortadas.append(linha[:fim])
    return cortadas


@pytest.mark.filterwarnings("ignore:Workbook contains no default style")
def test_le_o_mesmo_que_o_openpyxl_com_textos_compartilhados_e_varias_abas():
    conteudo = load_sample_bytes("stf", "listar_estatisticas/classes.xlsx")

    lidas, esperadas = ler_xlsx(conteudo), _pelo_openpyxl(conteudo)

    assert list(lidas) == list(esperadas) == [
        "Protocolados", "Registrados à Presidência", "Distribuídos", "Julgamentos",
    ]
    assert {aba: _sem_vazias(linhas) for aba, linhas in lidas.items()} == {
        aba: _sem_vazias(linhas) for aba, linhas in esperadas.items()
    }


def test_le_o_mesmo_que_o_openpyxl_com_texto_na_celula():
    conteudo = load_sample_bytes("stf", "listar_informativos/informativos.xlsx")

    [lidas] = _valores(conteudo)
    [esperadas] = _pelo_openpyxl(conteudo).values()

    data = lidas[0].index("Data Julgamento")
    for linha in lidas[1:]:
        linha[data] = data_do_serial(linha[data]) if linha[data] is not None else None
    # O ``openpyxl`` mantém o número da linha, e o recorte do sample pula linhas.
    assert _sem_vazias(lidas) == _sem_vazias(esperadas)


def test_tipos_buracos_e_colunas_de_duas_letras():
    longa = [None] * 26 + ["AA"]
    conteudo = _planilha([["a", None, 1, 2.5, True, False], longa, [datetime.fromisoformat("2026-12-09T03:00:00")]])

    [linhas] = _valores(conteudo)

    assert linhas[:2] == [["a", None, 1, 2.5, True, False], longa]
    assert [type(valor) for valor in linhas[0]] == [str, type(None), int, float, bool, bool]
    assert data_do_serial(linhas[2][0]) == datetime.fromisoformat("2026-12-09T03:00:00")


def _trocar_a_aba(celulas: str) -> bytes:
    """Uma planilha com as ``celulas`` numa linha, para as formas que o ``openpyxl`` não grava."""
    origem = zipfile.ZipFile(io.BytesIO(_planilha([["a"]])))
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as destino:
        for nome in origem.namelist():
            xml = origem.read(nome)
            if nome == "xl/worksheets/sheet1.xml":
                xml = (
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                    f"<sheetData><row>{celulas}</row></sheetData></worksheet>"
                ).encode()
            destino.writestr(nome, xml)
    return saida.getvalue()


def test_celula_sem_referencia_erro_formula_e_anotacao_fonetica():
    conteudo = _trocar_a_aba(
        '<c><v>1</v></c><c t="e"><v>#N/A</v></c><c t="str"><f>A1</f><v>texto</v></c>'
        '<c t="inlineStr"><is><r><t>um </t></r><r><t>dois</t></r><rPh sb="0" eb="1"><t>x</t></rPh></is></c>'
        '<c t="inlineStr"/>'
    )

    assert list(ler_xlsx(conteudo).values()) == [[[1, None, "texto", "um dois", None]]]


def test_o_que_nao_e_planilha_levanta():
    with pytest.raises(ValueError, match="BadZipFile"):
        ler_xlsx(b"<html>manutencao</html>")
