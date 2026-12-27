"""``rtf_para_texto``: o texto que o eSAJ grava em RTF, sem o código."""
import pytest

from juscraper.common.rtf import rtf_para_texto


@pytest.mark.parametrize(
    ("rtf", "texto"),
    [
        ("Negaram provimento.", "Negaram provimento."),
        ("", ""),
        # Os grupos de fonte e os marcados com ``\*`` não são texto.
        (r"{\rtf1\ansi{\fonttbl{\f0 Arial;}}{\*\gen x;}\f0 Sim\par}", "Sim"),
        # Acento em cp1252 e em Unicode, com o caractere substituto depois.
        (r"{\rtf1\ansi Decis\'e3o\par n\u227 ?o}", "Decisão\nnão"),
        (r"{\rtf1\ansi \{a\} \'93x\'94\line fim}", "{a} “x”\nfim"),
    (
        r"{\rtf1 O \ldblquote caput\rdblquote  do art. 5\'ba \endash  n\'e3o\cell sim\row}",
        "O “caput” do art. 5º – não sim",
    ),
        # ``\uc0``: nada substitui o ``\uN``. O emoji vem em dois ``\uN``.
        (r"{\rtf1\uc0 n\u227o conhe\u231a \u55357\u56832}", "não conheça 😀"),
        (r"{\rtf1{\headerl cab}texto}", "texto"),
        ("{\\rtf1 um\\\ndois}", "um\ndois"),
    ],
)
def test_rtf_para_texto(rtf, texto):
    assert rtf_para_texto(rtf) == texto
