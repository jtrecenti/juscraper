"""Transliteração de texto para ASCII, sem dependência externa."""

import unicodedata

#: Exceções à decomposição NFKD, geradas a partir do ``unidecode``; os blocos
#: cobertos e a conferência caractere a caractere estão em ``tests/utils/test_texto.py``.
_SIMBOLOS = str.maketrans({
    "¡": "!",
    "¢": "C/",
    "£": "PS",
    "¤": "$?",
    "¥": "Y=",
    "¦": "|",
    "§": "SS",
    "¨": "\"",
    "©": "(c)",
    "«": "<<",
    "¬": "!",
    "®": "(r)",
    "¯": "-",
    "°": "deg",
    "±": "+-",
    "´": "'",
    "µ": "u",
    "¶": "P",
    "·": "*",
    "¸": ",",
    "»": ">>",
    "¼": " 1/4",
    "½": " 1/2",
    "¾": " 3/4",
    "¿": "?",
    "Æ": "AE",
    "Ð": "D",
    "×": "x",
    "Ø": "O",
    "Þ": "Th",
    "ß": "ss",
    "æ": "ae",
    "ð": "d",
    "÷": "/",
    "ø": "o",
    "þ": "th",
    "Đ": "D",
    "đ": "d",
    "Ħ": "H",
    "ħ": "h",
    "ı": "i",
    "ĸ": "k",
    "Ł": "L",
    "ł": "l",
    "ŉ": "'n",
    "Ŋ": "NG",
    "ŋ": "ng",
    "Œ": "OE",
    "œ": "oe",
    "Ŧ": "T",
    "ŧ": "t",
    "\u200b": " ",  # zero width space
    "‐": "-",
    "‑": "-",
    "‒": "-",
    "–": "-",
    "—": "--",
    "―": "--",
    "‖": "||",
    "‗": "_",
    "‘": "'",
    "’": "'",
    "‚": ",",
    "‛": "'",
    "“": "\"",
    "”": "\"",
    "„": ",,",
    "‟": "\"",
    "†": "+",
    "‡": "++",
    "•": "*",
    "‣": "*>",
    "‧": ".",
    "\u2028": "\n",  # line separator
    "\u2029": "\n\n",  # paragraph separator
    "‰": "%0",
    "‱": "%00",
    "′": "'",
    "″": "''",
    "‴": "'''",
    "‵": "`",
    "‶": "``",
    "‷": "```",
    "‸": "^",
    "‹": "<",
    "›": ">",
    "※": "*",
    "‽": "!?",
    "‾": "-",
    "‿": "_",
    "⁀": "-",
    "⁁": "^",
    "⁂": "***",
    "⁃": "--",
    "⁄": "/",
    "⁅": "-[",
    "⁆": "]-",
    "⁊": "&",
    "⁋": "PP",
    "⁌": "(]",
    "⁍": "[)",
    "⁎": "*",
    "⁒": "%",
    "⁓": "~",
    "⁗": "''''",
    "ƒ": "f",
    "℃": "degC",
    "™": "(tm)",
    "←": "-",
    "→": "-",
    "≠": "",
    "≤": "<=",
    "≥": ">=",
})


def para_ascii(texto: str) -> str:
    """Leva ``texto`` a ASCII: tira acentos e troca símbolos tipográficos.

    As letras acentuadas perdem o acento pela decomposição Unicode (NFKD):
    ``"Órgão"`` vira ``"Orgao"``, ``"nº"`` vira ``"no"``. Aspas, travessões e
    outros símbolos viram os equivalentes digitáveis (``“…”`` vira ``"..."``,
    ``–`` vira ``-``, ``´`` vira ``'``), na mesma forma que o pacote
    ``unidecode`` dava. O caractere sem equivalente conhecido é descartado.

    Args:
        texto: texto a transliterar.

    Returns:
        O texto só com caracteres ASCII.

    Examples: Exemplo
        >>> para_ascii("Órgão julgador")
        'Orgao julgador'
        >>> para_ascii("“GUERRILHA DO ARAGUAIA” – PROVIDÊNCIAS")
        '"GUERRILHA DO ARAGUAIA" - PROVIDENCIAS'
    """
    decomposto = unicodedata.normalize("NFKD", texto.translate(_SIMBOLOS))
    return decomposto.encode("ascii", "ignore").decode("ascii")
