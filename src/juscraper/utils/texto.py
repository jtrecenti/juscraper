"""Transliteração de texto para ASCII, sem dependência externa."""

import unicodedata

#: Símbolos que a decomposição Unicode não leva a ASCII, com a forma que o
#: ``unidecode`` dava a eles. A lista cobre os símbolos não-ASCII dos samples
#: de ``tests/`` cuja decomposição perderia o caractere, para que rótulos e
#: nomes que já passavam pelo ``unidecode`` não mudem de forma.
_SIMBOLOS = str.maketrans({
    " ": " ",  # espaço não separável
    "“": '"',
    "”": '"',
    "„": ",,",
    "‘": "'",
    "’": "'",
    "‚": ",",
    "«": "<<",
    "»": ">>",
    "‹": "<",
    "›": ">",
    "–": "-",
    "—": "--",
    "‐": "-",
    "‑": "-",
    "−": "-",
    "•": "*",
    "·": "*",
    "●": "*",
    "×": "x",
    "°": "deg",
    "§": "SS",
    "®": "(r)",
    "©": "(c)",
    "¿": "?",
    "¡": "!",
    "½": " 1/2",
    "¼": " 1/4",
    "¾": " 3/4",
    "№": "No. ",
    "ß": "ss",
    "æ": "ae",
    "Æ": "AE",
    "ø": "o",
    "Ø": "O",
    "œ": "oe",
    "Œ": "OE",
    "ð": "d",
    "Ð": "D",
    "þ": "th",
    "Þ": "Th",
    "ł": "l",
    "Ł": "L",
    "€": "EUR",
})


def para_ascii(texto: str) -> str:
    """Leva ``texto`` a ASCII: tira acentos e troca símbolos tipográficos.

    As letras acentuadas perdem o acento pela decomposição Unicode (NFKD):
    ``"Órgão"`` vira ``"Orgao"``, ``"nº"`` vira ``"no"``. Aspas e travessões
    tipográficos viram os equivalentes digitáveis (``“…”`` vira ``"..."``,
    ``–`` vira ``-``), na mesma forma que o pacote ``unidecode`` dava. O
    caractere sem equivalente conhecido é descartado.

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
