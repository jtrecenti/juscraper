"""Testes de :mod:`juscraper.utils.texto`.

:func:`~juscraper.utils.texto.para_ascii` substitui o ``unidecode``;
:func:`~juscraper.utils.texto.sem_acento` é a fonte única da remoção de
acentos, conferida pelo gate no fim deste arquivo.
"""

import ast
import unicodedata
from typing import TypeGuard

import pytest

from juscraper.utils.texto import para_ascii, sem_acento
from tests._ast_do_pacote import arvores_do_pacote

#: Blocos em que ``para_ascii`` promete o mesmo resultado do ``unidecode``:
#: Latin-1, Latin Extended-A, Pontuação Geral e os símbolos avulsos da tabela.
_AVULSOS = [0x192, 0x2103, 0x2122, 0x2190, 0x2192, *range(0x2260, 0x2266)]
_COBERTOS = [
    chr(c)
    for c in [*range(0xA0, 0x180), *range(0x2000, 0x2070), *_AVULSOS]
    if unicodedata.category(chr(c)) != "Cn"
]


def test_para_ascii_igual_ao_unidecode_nos_blocos_cobertos() -> None:
    # O unidecode fica só no extra dev, como referência; o pacote não depende dele.
    unidecode = pytest.importorskip("unidecode").unidecode
    diferentes = {ch: (para_ascii(ch), unidecode(ch)) for ch in _COBERTOS if para_ascii(ch) != unidecode(ch)}
    assert diferentes == {}


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # Rótulos do cjsg do eSAJ, que viram nome de coluna.
        ("Órgão julgador", "Orgao julgador"),
        ("Data de publicação", "Data de publicacao"),
        ("Nº do processo", "No do processo"),
        # Nomes de caso do TRF3, com aspas e travessões tipográficos.
        ("“GUERRILHA DO ARAGUAIA”", '"GUERRILHA DO ARAGUAIA"'),
        ("CASOS BRASILEIROS – PROVIDÊNCIAS", "CASOS BRASILEIROS - PROVIDENCIAS"),
        ("CORTE IDH", "CORTE IDH"),
        # Acento agudo usado como apóstrofo não vira espaço.
        ("D´Avila", "D'Avila"),
        # Seção do TJRS.
        ("Cível", "Civel"),
        # Fora dos blocos cobertos vale a decomposição; sem equivalente, sai.
        ("ﬁm", "fim"),
        ("a☃b", "ab"),
        ("", ""),
    ],
)
def test_para_ascii(texto: str, esperado: str) -> None:
    assert para_ascii(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Órgão julgador", "Orgao julgador"),
        ("CRISTÓVÃO SUTER", "CRISTOVAO SUTER"),
        ("àâêôüÀÂÊÔÜ", "aaeouAAEOU"),
        ("Ação", "Acao"),
        ("DECISÃO", "DECISAO"),
        # "ª" e "º" não são acento: ficam (``para_ascii`` daria "2a" e "no").
        ("2ª Câmara Cível", "2ª Camara Civel"),
        ("nº do processo", "nº do processo"),
        # Caixa, aspas e travessões ficam como estão.
        ("“Cível” – ß", "“Civel” – ß"),
        ("", ""),
    ],
)
def test_sem_acento(texto: str, esperado: str) -> None:
    assert sem_acento(texto) == esperado


_DECOMPOSICAO = {"normalize", "combining"}


def _usa_decomposicao(no: ast.AST) -> TypeGuard[ast.Attribute | ast.ImportFrom]:
    """``unicodedata.normalize``/``combining``, pelo atributo ou por ``from unicodedata import``."""
    if isinstance(no, ast.Attribute):
        return no.attr in _DECOMPOSICAO and isinstance(no.value, ast.Name) and no.value.id == "unicodedata"
    if isinstance(no, ast.ImportFrom) and no.module == "unicodedata":
        return any(alias.name in _DECOMPOSICAO for alias in no.names)
    return False


def test_decomposicao_unicode_so_em_utils_texto() -> None:
    """``unicodedata.normalize`` e ``unicodedata.combining`` só aparecem em ``utils/texto.py``.

    Remover acento é :func:`sem_acento` (NFD, mantém "ª" e "º"); levar a ASCII
    é :func:`para_ascii` (NFKD). A mesma remoção já esteve escrita à mão no
    TJMT, no TJRR e no cpopg do TJSP.
    """
    fora = [
        f"{modulo}:{no.lineno}"
        for modulo, arvore in arvores_do_pacote().items()
        if modulo != "utils/texto.py"
        for no in ast.walk(arvore)
        if _usa_decomposicao(no)
    ]
    assert fora == []
