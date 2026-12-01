"""Testes de :func:`juscraper.utils.texto.para_ascii`, que substitui o ``unidecode``."""

import unicodedata

import pytest

from juscraper.utils.texto import para_ascii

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
