"""Remoção de acentos, transliteração para ASCII e chave de comparação de texto, sem dependência externa."""

import re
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

# Só o texto com algum símbolo da tabela passa por ``str.translate``: no Python,
# ``translate`` com dicionário consulta o mapa em cada caractere de strings não-ASCII.
_SIMBOLOS_RE = re.compile("[" + "".join(re.escape(chr(codigo)) for codigo in _SIMBOLOS) + "]")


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
    if texto.isascii():
        return texto
    if _SIMBOLOS_RE.search(texto) is not None:
        texto = texto.translate(_SIMBOLOS)
    decomposto = unicodedata.normalize("NFKD", texto)
    return decomposto.encode("ascii", "ignore").decode("ascii")


def sem_acento(texto: str) -> str:
    """Tira os acentos de ``texto`` e mantém o resto como está.

    A decomposição NFD separa a letra da marca de acento (``"Á"`` vira ``"A"``
    mais o acento agudo combinante), e a marca é descartada; a cedilha também
    é marca e sai (``"ç"`` vira ``"c"``). Ao contrário de :func:`para_ascii`,
    que decompõe por NFKD e troca os símbolos, ``"ª"`` e ``"º"`` ficam como
    estão (``"2ª CÂMARA"`` vira ``"2ª CAMARA"``), assim como aspas, travessões
    e a caixa das letras.

    Args:
        texto: texto de onde tirar os acentos.

    Returns:
        O texto sem as marcas de acento.

    Examples: Exemplo
        >>> sem_acento("2ª Câmara Cível")
        '2ª Camara Civel'
        >>> para_ascii("2ª Câmara Cível")
        '2a Camara Civel'
    """
    if texto.isascii():
        return texto
    return "".join(char for char in unicodedata.normalize("NFD", texto) if not unicodedata.combining(char))


def chave_de_comparacao(texto: str) -> str:
    """Forma de ``texto`` para comparar o que o usuário digita com um nome do portal.

    Os dois lados passam por esta função e se comparam pela chave: em ASCII
    (:func:`para_ascii`), com os espaços juntados e sem diferença de caixa.
    Assim ``"cristovao  suter "`` casa com ``"CRISTÓVÃO SUTER"``, e
    ``"guerrilha do araguaia"`` com ``“GUERRILHA DO ARAGUAIA”``: quem digita
    não reproduz acentos, espaços duplos, aspas e travessões tipográficos que
    os rótulos do portal trazem. ``"2ª"`` vira ``"2a"`` dos dois lados.

    A chave serve para comparar; o valor que vai ao portal é o do lado do
    portal, salvo quando ele já está na forma da chave (a seção do TJRS,
    ``"civel"`` ou ``"crime"``). Para mandar o texto sem acento e com ``"ª"``
    e ``"º"``, use :func:`sem_acento`; para levar o texto a ASCII mantendo
    caixa e espaços, :func:`para_ascii`.

    Args:
        texto: texto digitado ou nome lido do portal.

    Returns:
        A chave de comparação; vazia quando ``texto`` não tem caractere com
            equivalente em ASCII além de espaços.

    Examples: Exemplo
        >>> chave_de_comparacao("  CRISTÓVÃO   Suter ")
        'cristovao suter'
        >>> chave_de_comparacao("CASOS BRASILEIROS – PROVIDÊNCIAS")
        'casos brasileiros - providencias'
        >>> chave_de_comparacao("2ª Câmara") == chave_de_comparacao("2a camara")
        True
    """
    return " ".join(para_ascii(texto).split()).casefold()
