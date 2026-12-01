"""Testes de :func:`juscraper.utils.texto.para_ascii`, que substitui o ``unidecode``."""

import pytest

from juscraper.utils.texto import para_ascii


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # Rótulos do cjsg do eSAJ, que viram nome de coluna.
        ("Órgão julgador", "Orgao julgador"),
        ("Relator(a)", "Relator(a)"),
        ("Data de publicação", "Data de publicacao"),
        ("Nº do processo", "No do processo"),
        # Nomes de caso do TRF3, com aspas e travessões tipográficos.
        ("“GUERRILHA DO ARAGUAIA”", '"GUERRILHA DO ARAGUAIA"'),
        ("CASOS BRASILEIROS – PROVIDÊNCIAS", "CASOS BRASILEIROS - PROVIDENCIAS"),
        ("CORTE IDH — BRASÍLIA", "CORTE IDH -- BRASILIA"),
        ("‘a’ „b” «c» ‹d›", "'a' ,,b\" <<c>> <d>"),
        # Seção do TJRS.
        ("Cível", "Civel"),
        ("Crime", "Crime"),
        # Símbolos que a decomposição Unicode perderia, na forma do unidecode.
        ("Art. 5º, § 2º", "Art. 5o, SS 2o"),
        ("30°C", "30degC"),
        ("• item · outro", "* item * outro"),
        ("½ ¼", " 1/2  1/4"),
        ("ß Æ ø Þ €", "ss AE o Th EUR"),
        # Ligadura e reticências decompõem por NFKD.
        ("ﬁm…", "fim..."),
        # Sem equivalente conhecido: descartado.
        ("a☃b", "ab"),
        ("", ""),
    ],
)
def test_para_ascii(texto: str, esperado: str) -> None:
    assert para_ascii(texto) == esperado


def test_para_ascii_devolve_so_ascii() -> None:
    texto = "".join(chr(c) for c in range(0x80, 0x3000))
    assert para_ascii(texto).isascii()
