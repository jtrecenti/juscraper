"""Leitura de ``DD/MM/AAAA``: ``ler_data_br``, ``coerce_br_date_columns`` e a regra contra o parser solto.

Cada raspador lia a data brasileira do portal do seu jeito (``split("/")``,
``strptime``, ``pd.to_datetime`` com ``"%d/%m/%Y"``, regex), com rigores
diferentes: o Falcão aceitava ``"1/2/24"`` como ano 24, o ``strptime`` aceita
dia e mês com um dígito, o eSAJ recusava os dois. A trava de documento fora
da janela (``data_do_item`` em ``utils/divisao_por_data.py``) fica tão forte
quanto o parser mais frouxo, então a leitura passa por um helper só.
"""
from __future__ import annotations

import ast
from datetime import date
from typing import TypeGuard

import pandas as pd
import pytest

from juscraper.aggregators.falcao.parse import data_juntada
from juscraper.core.parse_utils import FORMATO_DATA_BR, coerce_br_date_columns, ler_data_br
from juscraper.utils.params import to_iso_date
from tests._ast_do_pacote import arvores_do_pacote, nos_com_escopo


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # eSAJ (movimentações), Falcão (dataJuntada), TJPB, TJPI, TJSC, TJTO, TJMG, TJPE...
        ("24/09/2025", date(2025, 9, 24)),
        (" 24/09/2025\n", date(2025, 9, 24)),
        ("29/02/2024", date(2024, 2, 29)),
    ],
)
def test_ler_data_br_aceita_dd_mm_aaaa(texto, esperado):
    assert ler_data_br(texto) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "1/2/2024",  # o strptime aceitava dia e mês com um dígito
        "01/02/24",  # o split("/") do Falcão lia como ano 24
        "1/2/24",
        "31/02/2024",
        "29/02/2023",
        "00/01/2024",
        "01/13/2024",
        "2024-02-01",
        "01-02-2024",
        "01/02/2024x",
        "２４/０９/２０２５",  # dígitos fora de 0-9
        "01/02/2024 10:00:00",  # hora só com com_hora=True
        "",
        None,
        20240201,
        date(2024, 2, 1),
    ],
)
def test_ler_data_br_recusa_fora_do_formato(texto):
    assert ler_data_br(texto) is None


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # TJGO: data com ou sem hora depois de "Publicado em" ou "Julgado em".
        ("24/09/2025 15:10:17", date(2025, 9, 24)),
        ("24/09/2025 15:10", date(2025, 9, 24)),
        ("24/09/2025", date(2025, 9, 24)),
        ("24/09/2025 25:00:00", None),
        ("24/09/2025 15:60:00", None),
        ("24/09/2025 1:00:00", None),
        ("24/09/202515:10:17", None),
    ],
)
def test_ler_data_br_com_hora(texto, esperado):
    assert ler_data_br(texto, com_hora=True) == esperado


def test_coerce_br_date_columns_estrito_e_nat_na_celula_vazia():
    df = pd.DataFrame({"data": ["24/09/2025", "1/2/2024", None, "31/02/2024", " 01/02/2024 "], "outra": [1] * 5})
    coerce_br_date_columns(df, ["data", "ausente"])
    assert df["data"].iloc[0] == date(2025, 9, 24)
    assert df["data"].iloc[4] == date(2024, 2, 1)
    assert all(pd.isna(v) for v in df["data"].iloc[1:4])
    assert df["outra"].tolist() == [1] * 5


def test_coerce_br_date_columns_df_vazio():
    df = pd.DataFrame(columns=["data"])
    assert coerce_br_date_columns(df, ["data"]) is df


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("24/09/2025", "2025-09-24"),
        ("2025-09-24", "2025-09-24"),
        ("1/2/2024", "2024-02-01"),  # antes saía "2024-2-1"
        (date(2024, 2, 1), "2024-02-01"),  # antes levantava AttributeError
        ("31/02/2024", "31/02/2024"),  # antes saía "2024-02-31"
        (None, None),
        ("", ""),
    ],
)
def test_to_iso_date_converte_a_entrada_do_usuario(entrada, esperado):
    assert to_iso_date(entrada) == esperado


@pytest.mark.parametrize(
    ("doc", "esperado"),
    [
        ({"dataJuntada": "10/03/2024"}, date(2024, 3, 10)),
        ({"dataJuntada": "1/2/24"}, None),
        ({"dataJuntada": None}, None),
        ({}, None),
    ],
)
def test_data_juntada_do_falcao_usa_a_regra_estrita(doc, esperado):
    assert data_juntada(doc) == esperado


# (arquivo, escopo) que podem ler ``DD/MM/AAAA`` sem ``ler_data_br``.
PERMITIDOS = {
    # Entrada do usuário, tolerante de propósito (aceita "1/2/2024"); sai no formato do backend.
    ("utils/params.py", "<módulo>"),
}


def _e_formato_br(no: ast.AST) -> bool:
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return no.value.startswith(FORMATO_DATA_BR)
    return isinstance(no, ast.Name) and no.id == "FORMATO_DATA_BR"


def _le_data_br_solta(no: ast.AST) -> TypeGuard[ast.Call | ast.Tuple | ast.List]:
    """Leitura de ``DD/MM/AAAA`` fora do helper.

    ``strptime(x, "%d/%m/%Y...")``, ``format=``/``date_format="%d/%m/%Y"``,
    ``dayfirst=True`` ou uma tupla/lista de formatos com ``"%d/%m/%Y..."``
    (o laço de ``strptime`` por formato).
    """
    if isinstance(no, ast.Tuple | ast.List):
        return any(_e_formato_br(elt) for elt in no.elts)
    if not isinstance(no, ast.Call):
        return False
    if any(kw.arg == "dayfirst" and getattr(kw.value, "value", None) is True for kw in no.keywords):
        return True
    nome = no.func.attr if isinstance(no.func, ast.Attribute) else getattr(no.func, "id", "")
    if nome == "strptime" and len(no.args) >= 2 and _e_formato_br(no.args[1]):
        return True
    return any(kw.arg in {"format", "date_format"} and _e_formato_br(kw.value) for kw in no.keywords)


def test_data_br_do_portal_so_por_ler_data_br():
    violacoes = [
        f"src/juscraper/{caminho}:{no.lineno} em {escopo}"
        for caminho, arvore in arvores_do_pacote().items()
        for escopo, no, _ in nos_com_escopo(arvore)
        if _le_data_br_solta(no) and (caminho, escopo) not in PERMITIDOS
    ]
    assert violacoes == [], (
        "Leitura de DD/MM/AAAA fora de ler_data_br/coerce_br_date_columns "
        "(juscraper.core.parse_utils), que aplicam a regra estrita:\n" + "\n".join(violacoes)
    )


def test_regra_contra_parser_solto_pega_os_formatos_antigos():
    codigo = (
        'datetime.strptime(raw, "%d/%m/%Y %H:%M:%S")\n'
        'pd.to_datetime(df[c], format="%d/%m/%Y", errors="coerce")\n'
        'coerce_date_columns(df, cols, date_format="%d/%m/%Y")\n'
        'for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):\n'
        '    datetime.strptime(raw, fmt)\n'
        'pd.to_datetime(s, dayfirst=True)\n'
        'datetime.strptime(raw, "%Y-%m-%d")\n'
        'valor.strftime("%d/%m/%Y")\n'
    )
    achados = [no.lineno for _, no, _ in nos_com_escopo(ast.parse(codigo)) if _le_data_br_solta(no)]
    assert achados == [1, 2, 3, 4, 6]


def _nome_chamado(no: ast.AST) -> str | None:
    if not isinstance(no, ast.Call):
        return None
    return no.func.attr if isinstance(no.func, ast.Attribute) else getattr(no.func, "id", None)


_CONVERSORES_DA_ENTRADA = frozenset({"coerce_brazilian_date", "to_br_date", "to_iso_date"})


def _le_entrada_pelo_leitor_do_portal(no: ast.AST) -> TypeGuard[ast.Call]:
    """``ler_data_br(coerce_brazilian_date(...))``: a entrada do usuário lida pelo leitor estrito do portal."""
    return (
        isinstance(no, ast.Call)
        and _nome_chamado(no) == "ler_data_br"
        and bool(no.args)
        and _nome_chamado(no.args[0]) in _CONVERSORES_DA_ENTRADA
    )


def test_data_do_usuario_so_por_ler_data_usuario():
    """A data do usuário vira ``date`` por ``ler_data_usuario`` (``utils/params.py``), não pelo leitor do portal."""
    violacoes = [
        f"src/juscraper/{caminho}:{no.lineno} em {escopo}"
        for caminho, arvore in arvores_do_pacote().items()
        for escopo, no, _ in nos_com_escopo(arvore)
        if _le_entrada_pelo_leitor_do_portal(no)
    ]
    assert violacoes == []
    for codigo in (
        "ler_data_br(coerce_brazilian_date(v, F))",
        "parse_utils.ler_data_br(params.coerce_brazilian_date(v, F))",
        "ler_data_br(to_br_date(v))",
        "ler_data_br(to_iso_date(v))",
    ):
        assert _le_entrada_pelo_leitor_do_portal(ast.parse(codigo, mode="eval").body), codigo
