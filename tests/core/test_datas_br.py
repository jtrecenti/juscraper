"""Leitura de ``DD/MM/AAAA``: ``ler_data_br``, ``coerce_br_date_columns`` e a regra contra o parser solto.

Cada raspador lia a data brasileira do portal do seu jeito (``split("/")``,
``strptime``, ``pd.to_datetime`` com ``"%d/%m/%Y"``, regex), com rigores
diferentes: o Falcão aceitava ``"1/2/24"`` como ano 24, o ``strptime`` aceita
dia e mês com um dígito, o eSAJ recusava os dois. A trava de documento fora
da janela (``data_do_item`` em ``utils/divisao/coleta.py``) fica tão forte
quanto o parser mais frouxo, então a leitura passa por um helper só.
"""
from __future__ import annotations

import ast
from datetime import date, datetime
from typing import TypeGuard

import pandas as pd
import pytest

from juscraper.aggregators.falcao.parse import data_juntada
from juscraper.common.datas import ler_data_br, ler_data_e_hora_iso, ler_data_hora_br, ler_data_iso
from juscraper.core.tabelas import coerce_br_date_columns
from tests._ast_do_pacote import (
    CONVERSORES_DA_DATA_DO_USUARIO,
    argumento_nomeado,
    arvores_do_pacote_com,
    e_formato_br,
    nome_chamado,
    nos_com_escopo,
)
from tests._tooling import exigir_sem_sobra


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
    assert df["data"].dtype == object
    assert df["data"].iloc[0] == date(2025, 9, 24)
    assert df["data"].iloc[4] == date(2024, 2, 1)
    assert all(v is pd.NaT for v in df["data"].iloc[1:4])
    assert df["outra"].tolist() == [1] * 5


def test_coerce_br_date_columns_df_vazio():
    df = pd.DataFrame(columns=["data"])
    assert coerce_br_date_columns(df, ["data"]) is df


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


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # STM: autuação e movimentações.
        ("24/09/2025 15:10:17", datetime.fromisoformat("2025-09-24T15:10:17")),
        (" 24/09/2025 15:10\n", datetime.fromisoformat("2025-09-24T15:10")),
        ("24/09/2025", None),
        ("31/02/2024 10:00:00", None),
        ("01/02/2024 25:00:00", None),
        ("1/2/2024 10:00:00", None),
        ("", None),
        (None, None),
    ],
)
def test_ler_data_hora_br_guarda_a_hora_com_a_regra_estrita(texto, esperado):
    assert ler_data_hora_br(texto) == esperado


# (arquivo, escopo) que podem ler ``DD/MM/AAAA`` sem ``ler_data_br``.
PERMITIDOS = {
    # Entrada do usuário, tolerante de propósito (aceita "1/2/2024"); sai no formato do backend.
    ("common/datas.py", "<módulo>"),
}


def _le_data_br_solta(no: ast.AST) -> TypeGuard[ast.Call | ast.Tuple | ast.List]:
    """Leitura de ``DD/MM/AAAA`` fora do helper.

    ``strptime(x, "%d/%m/%Y...")``, ``format=``/``date_format="%d/%m/%Y"``,
    ``dayfirst=True`` ou uma tupla/lista de formatos com ``"%d/%m/%Y..."``
    (o laço de ``strptime`` por formato).
    """
    if isinstance(no, ast.Tuple | ast.List):
        return any(e_formato_br(elt) for elt in no.elts)
    if not isinstance(no, ast.Call):
        return False
    if getattr(argumento_nomeado(no, "dayfirst"), "value", None) is True:
        return True
    if nome_chamado(no) == "strptime" and len(no.args) >= 2 and e_formato_br(no.args[1]):
        return True
    return any(kw.arg in {"format", "date_format"} and e_formato_br(kw.value) for kw in no.keywords)


def test_data_br_do_portal_so_por_ler_data_br():
    soltas = [
        (caminho, escopo, no.lineno)
        for caminho, arvore in arvores_do_pacote_com("%d/%m/%Y", "FORMATO_DATA_BR", "dayfirst").items()
        for escopo, no, _ in nos_com_escopo(arvore)
        if _le_data_br_solta(no)
    ]
    violacoes = [
        f"src/juscraper/{caminho}:{linha} em {escopo}"
        for caminho, escopo, linha in soltas
        if (caminho, escopo) not in PERMITIDOS
    ]
    assert violacoes == [], (
        "Leitura de DD/MM/AAAA fora de ler_data_br/coerce_br_date_columns "
        "(juscraper.common.datas e juscraper.core.tabelas), que aplicam a regra estrita:\n" + "\n".join(violacoes)
    )
    exigir_sem_sobra("PERMITIDOS", PERMITIDOS, {(caminho, escopo) for caminho, escopo, _ in soltas})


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


def _le_entrada_pelo_leitor_do_portal(no: ast.AST) -> TypeGuard[ast.Call]:
    """``ler_data_br(coerce_brazilian_date(...))``: a entrada do usuário lida pelo leitor estrito do portal."""
    return (
        isinstance(no, ast.Call)
        and nome_chamado(no) == "ler_data_br"
        and bool(no.args)
        and nome_chamado(no.args[0]) in CONVERSORES_DA_DATA_DO_USUARIO
    )


def test_data_do_usuario_so_por_ler_data_usuario():
    """A data do usuário vira ``date`` por ``ler_data_usuario`` (``common/datas.py``), não pelo leitor do portal."""
    violacoes = [
        f"src/juscraper/{caminho}:{no.lineno} em {escopo}"
        for caminho, arvore in arvores_do_pacote_com("ler_data_br").items()
        for escopo, no, _ in nos_com_escopo(arvore)
        if _le_entrada_pelo_leitor_do_portal(no)
    ]
    assert violacoes == []
    for codigo in (
        "ler_data_br(coerce_brazilian_date(v, F))",
        "datas.ler_data_br(datas.coerce_brazilian_date(v, F))",
        "ler_data_br(to_br_date(v))",
    ):
        assert _le_entrada_pelo_leitor_do_portal(ast.parse(codigo, mode="eval").body), codigo


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("2024-03-05", date(2024, 3, 5)),
        (" 0015-11-10 ", date(15, 11, 10)),  # o TJPA tem anos assim no índice
        ("8201-05-09", date(8201, 5, 9)),
        ("20240305", None),  # ``date.fromisoformat`` aceitaria
        ("2024-W10-2", None),
        ("2024-02-30", None),
        ("2024-03-05T10:00", None),
        ("", None),
        (None, None),
    ],
)
def test_ler_data_iso_so_aaaa_mm_dd(texto, esperado):
    assert ler_data_iso(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # PJe (dataDistribuicao): com milissegundos, com e sem fuso.
        ("2021-12-22T10:25:23.531", date(2021, 12, 22)),
        ("2021-12-22T23:10:17-03:00", date(2021, 12, 22)),
        ("2021-12-22T23:10:17Z", date(2021, 12, 22)),
        ("2021-12-22T10:25", date(2021, 12, 22)),
        ("2021-12-22", date(2021, 12, 22)),
        ("8201-01-01T00:00:00", date(8201, 1, 1)),
        ("2021-12-22Tlixo", None),
        ("2021-12-22T25:00:00", None),
        # TJPE (dataJulgamentoString): espaço no lugar do ``T``.
        ("2021-12-22 10:25:23.88", date(2021, 12, 22)),
        ("2021-12-22  10:25:23", None),
        ("2021-02-30T10:00", None),
    ],
)
def test_ler_data_iso_com_hora_confere_e_descarta_a_hora(texto, esperado):
    assert ler_data_iso(texto, com_hora=True) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("2021-12-22T10:25:23.531", datetime.fromisoformat("2021-12-22T10:25:23.531000")),
        # PDPJ e TJPE cortam os zeros dos milissegundos; o nanossegundo fica no microssegundo.
        ("2020-04-22T19:28:49.17", datetime.fromisoformat("2020-04-22T19:28:49.170000")),
        ("2021-12-22 10:25:23.123456789", datetime.fromisoformat("2021-12-22T10:25:23.123456")),
        ("2021-12-22T10:25", datetime.fromisoformat("2021-12-22T10:25")),
        ("8201-01-01T08:00:00", datetime.fromisoformat("8201-01-01T08:00")),
        # Sem hora.
        ("2021-12-22", None),
        ("2021-12-22T25:00:00", None),
        ("2021-02-30T10:00", None),
        (None, None),
    ],
)
def test_ler_data_e_hora_iso_guarda_a_hora_sem_fuso_como_veio(texto, esperado):
    data, data_hora = ler_data_e_hora_iso(texto)
    assert data_hora == esperado
    assert data == ler_data_iso(texto, com_hora=True)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # UTC tarde da noite em Brasília: o dia em UTC já é o seguinte (TJRN, ``dt_publicacao``).
        ("2026-11-20T01:30:40.805Z", datetime.fromisoformat("2026-11-19T22:30:40.805")),
        ("2026-11-20T02:59:59Z", datetime.fromisoformat("2026-11-19T23:59:59")),
        # A meia-noite de Brasília escrita em UTC fica no mesmo dia (TJRS, TJES, TJBA, TJDFT).
        ("2026-10-28T03:00:00.000Z", datetime.fromisoformat("2026-10-28T00:00")),
        # No horário de verão (até 2019), a meia-noite de Brasília é ``T02:00:00Z`` (TJES, TJDFT)...
        ("2013-02-01T02:00:00Z", datetime.fromisoformat("2013-02-01T00:00")),
        ("2015-11-11T02:00:00.000Z", datetime.fromisoformat("2015-11-11T00:00")),
        # ... e ``T03:00:00Z`` é 01:00: o offset fixo em -03:00 erraria as duas.
        ("2013-02-01T03:00:00Z", datetime.fromisoformat("2013-02-01T01:00")),
        # Offset explícito: a meia-noite de Cuiabá (TJMT) é 01:00 em Brasília, com ou sem horário de verão.
        ("2017-07-19T00:00:00-04:00", datetime.fromisoformat("2017-07-19T01:00")),
        ("2009-12-18T00:00:00-03:00", datetime.fromisoformat("2009-12-18T01:00")),
        ("2021-12-22T23:10:17-03:00", datetime.fromisoformat("2021-12-22T23:10:17")),
        ("2021-12-22T23:10:17+02:00", datetime.fromisoformat("2021-12-22T18:10:17")),
        ("2021-12-22T23:10:17-0300", datetime.fromisoformat("2021-12-22T23:10:17")),
        ("2021-12-22T10:25:23+00:00", datetime.fromisoformat("2021-12-22T07:25:23")),
    ],
)
def test_ler_data_e_hora_iso_com_fuso_sai_no_horario_de_brasilia(texto, esperado):
    data, data_hora = ler_data_e_hora_iso(texto)
    assert (data, data_hora) == (esperado.date(), esperado)  # o datetime com fuso não seria igual
    assert ler_data_iso(texto, com_hora=True) == esperado.date()


@pytest.mark.parametrize(
    "texto",
    [
        # O instante cai fora de 0001 a 9999 no horário de Brasília: fica o dia escrito, sem a hora.
        "0001-01-01T00:00:00Z",
        "9999-12-31T23:00:00-14:00",
        # O fuso fora do relógio não se converte.
        "2021-12-22T10:00:00+03:75",
        "2021-12-22T10:00:00+24:00",
    ],
)
def test_ler_data_e_hora_iso_com_fuso_fora_do_calendario_fica_o_dia_escrito(texto):
    assert ler_data_e_hora_iso(texto) == (date.fromisoformat(texto[:10]), None)
