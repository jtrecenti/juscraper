"""Texto: limpeza de HTML em texto, codificação, acentos e chave de comparação, sem dependência externa.

São os únicos leitores aceitos em ``src/`` para o HTML de campo de texto
(:func:`clean_html`, :func:`html_para_texto`); a árvore HTML (``lxml``) fica em
``core/html.py``.
"""
from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Iterable
from typing import overload

from .avisos import avisar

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


def palavras(texto: str) -> str:
    """As palavras e os números do texto, sem acento, caixa nem pontuação; o grau (``5°``) vale como ordinal (``5º``).

    Examples: Exemplo
        >>> palavras("Habeas Corpus (HC) 97.935")
        'habeas corpus hc 97935'
    """
    chave = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", chave_de_comparacao(texto.replace("°", "º")))
    return " ".join(re.findall("[a-z0-9]+", chave))


# Na chave de comparação, em que "Desª." já é "desa." e "Des.ª", "des.a": "Des.", "Des(a).", "Des.(a)",
# "Desembargadora", "Juíza", "Juiz(a) de Direito", "JDS. DES.".
_TITULOS_RE = re.compile(
    r"^(?:(?:jds\.?|des(?:a|\.a)?\.?|des\.?\(a\)\.?|desembargador(?:a|\(a\))?|juiz(?:a|\(a\))?(?: de direito)?) )+"
)


def chave_do_magistrado(nome: str) -> str:
    """A :func:`chave_de_comparacao` do nome de um magistrado, sem o título que o portal ou o usuário põe antes dele.

    Args:
        nome: Nome digitado ou lido do portal.

    Examples: Exemplo
        >>> chave_do_magistrado("JDS. DES. DANIEL VIANNA VARGAS")
        'daniel vianna vargas'
        >>> chave_do_magistrado("Desª. Túlia Neves") == chave_do_magistrado("Des(a). TULIA NEVES")
        True
        >>> {chave_do_magistrado(f"{t} Fulano") for t in ("Des", "Des.ª", "Desembargadora", "Juiz de Direito")}
        {'fulano'}
    """
    return _TITULOS_RE.sub("", chave_de_comparacao(nome))


# O que some em :func:`normalizar_texto`, que troca o ``\f`` e o ``\x0b`` por ``\n``. Os controles C0 e o DEL: lixo
# binário de documento antigo e marcas do Word (``"\x13 PAGE \x144\x15"`` no TJES), com que o ``DataFrame.to_excel``
# recusa a célula. E os invisíveis que separam letras de uma mesma palavra (``"MANDADO\u200c \u200cDE"`` no TJES,
# ``"§\xad 3º"`` no TJPI): hífen discricionário, largura zero, marcas de direção e BOM.
_SOMEM_RE = re.compile("[\x00-\x08\x0e-\x1f\x7f\xad\u200b-\u200f\u202a-\u202e\u2060\ufeff]")

# Caractere de controle C1 -> o caractere do windows-1252 com o mesmo byte
# (ver :func:`traduzir_c1_cp1252`). Os bytes 0x81, 0x8D, 0x8F, 0x90 e 0x9D não têm
# caractere no windows-1252 e ficam como vieram (cinco ocorrências, de ``\x9d`` e
# ``\x81``, nas movimentações do STM na coleta de 05/12/2026).
_C1_PARA_CP1252 = {
    chr(byte): bytes([byte]).decode("cp1252")
    for byte in range(0x80, 0xA0)
    if byte not in (0x81, 0x8D, 0x8F, 0x90, 0x9D)
}
# Só o trecho com controle C1 passa pelo mapa: o ``str.translate`` consultaria o
# mapa a cada caractere da página depois do primeiro acento.
_C1 = re.compile(f"[{''.join(_C1_PARA_CP1252)}]")
_C1_UTF8_PARA_CP1252 = {
    controle.encode("utf-8"): caractere.encode("utf-8") for controle, caractere in _C1_PARA_CP1252.items()
}
# Em UTF-8 todo controle C1 (U+0080..U+009F) começa pelo byte 0xC2: o prefixo literal deixa a ``re`` pular
# com ``memchr`` em C o texto que não tem esse byte (1,5x a 4,6x mais rápido nas páginas HTML reais).
_C1_UTF8 = re.compile(rb"\xc2[\x80\x82-\x8c\x8e\x91-\x9c\x9e\x9f]")

# Trechos que o navegador não mostra: comentários (o Word guarda neles o XML de
# estilos, que virava ``"Normal 0 21 false ..."`` no TJAP) e o conteúdo de
# ``<style>``, ``<script>`` e ``<title>`` (``"p{text-align: justify;}"`` no
# TJRN). Sem o fechamento, o comentário e esses blocos valem até o fim, como no navegador.
_SEM_TEXTO_RE = re.compile(
    r"<!--.*?(?:-->|\Z)|<(style|script|title)\b[^>]*>.*?(?:</\1\s*>|\Z)",
    re.DOTALL | re.IGNORECASE,
)
# O que abre tag depois do ``<``: letra, ``/`` ou ``?`` e letra, que abre a instrução de processamento
# que o navegador não mostra (``<?xml version="1.0"?>``, que abre cada peça do eproc do TJRS, e o
# ``<?xml:namespace prefix = o ... />`` do HTML do Word). ``"(<18 anos)"`` e ``"<?>"`` ficam.
_ABRE_TAG = r"[a-zA-Z/]|\?[a-zA-Z]"
# A tag cortada no fim do texto (``'<p dir="ltr" s...'``). Só pode começar no último
# ``<``, e é procurada só ali: tentada a cada ``<``, ela percorria até o ``>`` cada
# atributo ``data:...;base64,`` de imagem, com vários MB no inteiro teor do TJRS.
_TAG_CORTADA_RE = re.compile(rf"<(?:{_ABRE_TAG})[^<>\n]*\Z")
# Tags de bloco e ``<br>``, que abrem uma linha nova; ``<td>``/``<th>`` separam
# células com espaço. As demais (``<b>``, ``<span>``, ``<font>``...) somem sem
# deixar espaço, como no navegador: ``"<b>dano</b>,"`` vira ``"dano,"``.
_BLOCOS = (
    "address|article|aside|blockquote|body|br|caption|center|dd|details|div|dl|"
    "dt|fieldset|figcaption|figure|footer|form|h[1-6]|header|hr|html|li|main|"
    "nav|ol|p|pre|section|summary|table|tbody|tfoot|thead|tr|ul"
)
_TAG_BLOCO_RE = re.compile(rf"</?(?:{_BLOCOS})\b[^>]*>", re.IGNORECASE)
_TAG_CELULA_RE = re.compile(r"</?t[dh]\b[^>]*>", re.IGNORECASE)
# A tag fechada também pode abrir por ``!`` (``<!DOCTYPE>``, o ``<![endif]>`` do Word).
_TAG_ABERTA_RE = re.compile(rf"<(?:{_ABRE_TAG}|!)[^<>]*>")
# Marca o fim de linha até o fim da limpeza, para que o ``\n`` do código-fonte
# e o de ``&#10;`` contem como espaço.
_SEPARADOR_DE_LINHA = "\x00"


def clean_html(text: str | None, *, decode_entities: bool = True) -> str | None:
    r"""Converte HTML de campo curto (nome, classe, relator) em texto numa linha só.

    Lê o HTML como :func:`html_para_texto` e junta com espaço as linhas que ela separaria.

    Args:
        text: Conteúdo bruto. ``None``/string vazia são retornados sem alteração.
        decode_entities: Se ``True`` (default), decodifica as entidades HTML
            (``html.unescape``); se ``False``, elas ficam como vieram.

    Returns:
        Texto limpo numa linha, ou o input sem alteração quando vazio/``None``.

    Examples: Exemplo
        >>> clean_html("<p>Des.(a) <b>Fulano</b>,</p><p>relator</p>")
        'Des.(a) Fulano, relator'
    """
    if not text:
        return text
    return " ".join(_linhas_do_html(text, decode_entities=decode_entities))


def html_para_texto(text: str | None, *, preservar_quebras: bool = False) -> str | None:
    r"""Converte HTML de texto longo em texto com um parágrafo por linha.

    Para ementa e inteiro teor; campos curtos vão por :func:`clean_html`.
    ``<br>`` e as tags de bloco viram ``\n``; como no navegador, a quebra do
    código-fonte vale um espaço, as demais tags e a instrução de processamento
    (``<?xml ...?>``) somem sem deixar espaço, e comentários, ``<style>``,
    ``<script>`` e ``<title>`` saem com o conteúdo.
    Depois, :func:`normalizar_texto`, espaços colapsados e linhas vazias fora.

    Args:
        text: HTML bruto. ``None``/string vazia são retornados sem alteração.
        preservar_quebras: Se ``True``, a quebra de linha do texto também
            separa linhas, como ``<br>`` (texto em ``white-space: pre-line``).

    Returns:
        O texto com um parágrafo por linha, ou o input quando vazio/``None``.

    Examples: Exemplo
        >>> html_para_texto("<p>EMENTA: <b>DANO</b>, MORAL.</p><p>Recurso&nbsp;provido.</p>")
        'EMENTA: DANO, MORAL.\nRecurso provido.'
    """
    if not text:
        return text
    return "\n".join(_linhas_do_html(text, preservar_quebras=preservar_quebras))


def _linhas_do_html(
    text: str, *, preservar_quebras: bool = False, decode_entities: bool = True
) -> list[str]:
    """Linhas não vazias do texto de ``text``, como :func:`html_para_texto` as separa."""
    # O ``\x00`` da origem contaria como separador. Vira outro controle, que sai em ``_linhas``, e não some já aqui:
    # sem ele, o ``<`` solto encostaria numa letra e abriria tag.
    text = text.replace(_SEPARADOR_DE_LINHA, "\x01")
    if "<" in text:
        text = _SEM_TEXTO_RE.sub("", _sem_tag_cortada(text))
        if preservar_quebras:
            text = text.replace("\r", _SEPARADOR_DE_LINHA).replace("\n", _SEPARADOR_DE_LINHA)
        text = _TAG_BLOCO_RE.sub(_SEPARADOR_DE_LINHA, text)
        text = _TAG_ABERTA_RE.sub("", _TAG_CELULA_RE.sub(" ", text))
    elif preservar_quebras:
        text = text.replace("\r", _SEPARADOR_DE_LINHA).replace("\n", _SEPARADOR_DE_LINHA)
    if decode_entities and "&" in text:
        text = html.unescape(text)
    return _linhas(text.split(_SEPARADOR_DE_LINHA))


def texto_em_linhas(texto: str | None) -> str | None:
    r"""Texto puro com um parágrafo por linha: espaços de cada linha colapsados e linhas vazias fora.

    Para o texto longo que a origem já manda sem HTML. Passa por
    :func:`normalizar_texto`, e nada mais: ao contrário de :func:`html_para_texto`,
    não apaga o que parece tag (``<https://...>``, ``x<y e z>w``) nem decodifica
    entidades (``&sect``). Os parágrafos se separam em todo fim de linha do
    ``str.splitlines``: ``\n``, ``\r\n``, ``\r``, os separadores de linha e de
    parágrafo do Unicode (``\u2028``, ``\u2029``), ``\x0b``, ``\x0c`` e
    ``\x1c`` a ``\x1e``. No HTML, o navegador os mostra como espaço,
    e :func:`html_para_texto` também.

    Args:
        texto: Texto puro. ``None``/string vazia são retornados sem alteração.

    Returns:
        O texto com um parágrafo por linha (``""`` se só havia espaços), ou o input quando vazio/``None``.

    Examples: Exemplo
        >>> texto_em_linhas("EMENTA:  DANO\r\n   \n<https://x.jus.br> &sect 1")
        'EMENTA: DANO\n<https://x.jus.br> &sect 1'
    """
    if not texto:
        return texto
    # O C1 antes: para o ``splitlines``, o ``\x85`` (as reticências do windows-1252) é fim de linha.
    return "\n".join(_linhas(traduzir_c1_cp1252(texto).splitlines()))


def _linhas(partes: Iterable[str]) -> list[str]:
    r"""As ``partes`` não vazias, por :func:`normalizar_texto` e com os espaços de cada uma colapsados.

    Já separadas: a normalização tira o ``\x00`` e o ``\x1c`` a ``\x1e``, que separam linhas.
    """
    linhas = (" ".join(normalizar_texto(parte).split()) for parte in partes)
    return [linha for linha in linhas if linha]


def campo_de_texto(item: dict, campo: str, registro: object) -> str | None:
    """O ``campo`` de texto de ``item``, um registro da API; ``None``, com aviso, quando ele não é texto.

    Para o campo cru que vai a :func:`texto_em_linhas` ou :func:`html_para_texto`,
    que levantariam ``TypeError`` com ``True``, número ou objeto, e derrubariam
    a página inteira por um registro. Só o campo sai vazio: o resto da linha
    continua usável. O ``None`` (campo ausente) passa calado.

    Args:
        item: O registro cru da API.
        campo: A chave do campo no registro, que também vai no aviso.
        registro: O que identifica o registro no aviso (o número do processo).

    Returns:
        O texto, ou ``None`` quando o campo falta ou não é texto.

    Examples: Exemplo
        >>> campo_de_texto({"ementa": "EMENTA: DANO"}, "ementa", "0001-02.2026.8.07.0001")
        'EMENTA: DANO'
    """
    valor = item.get(campo)
    if valor is None or isinstance(valor, str):
        return valor
    avisar(f"O campo {campo} do registro {registro} veio como {type(valor).__name__}, e não como texto; sai vazio.")
    return None


def _sem_tag_cortada(text: str) -> str:
    """``text`` sem a tag cortada no fim (:data:`_TAG_CORTADA_RE`), que começa no último ``<``.

    Cortar antes de tirar comentários e blocos dá o mesmo texto: a tag cortada
    não tem ``>``, e por isso não fica dentro de um comentário ou bloco fechado.
    """
    inicio = text.rfind("<")
    if inicio >= 0 and _TAG_CORTADA_RE.match(text, inicio):
        return text[:inicio]
    return text


#: O inverso de :data:`_C1_PARA_CP1252`: o caractere do windows-1252 -> o byte 0x80-0x9F.
_CP1252_ALTO = {caractere: ord(controle) for controle, caractere in _C1_PARA_CP1252.items()}
#: Um par de mojibake: o primeiro byte de um caractere UTF-8 de dois bytes lido como windows-1252 ("Ã", "Â")
#: seguido do segundo byte lido do mesmo jeito (0x80-0xBF: o caractere do windows-1252 ou o controle C1 cru).
_PAR_MOJIBAKE = re.compile("[ÂÃ][\x80-\xbf" + "".join(_CP1252_ALTO) + "]")
#: Aspas, aspas angulares e reticências (cruas ou do windows-1252), que também fecham uma palavra terminada
#: num "Ã" legítimo (``"“MAÇÔ``).
_FECHAM_PALAVRA = frozenset("”’»«…\x94\x92\x85")


def _par_legitimo(par: re.Match[str]) -> bool:
    """Se o par é um "Ã" legítimo seguido de espaço ou pontuação, e não mojibake.

    O espaço sem quebra conta só depois de maiúscula; aspas e reticências, só sem letra
    depois (o ``"ANTÃ”NIO"`` é o ``Ô``).
    """
    texto, inicio, fim = par.string, par.start(), par.end()
    if texto[inicio + 1] == "\xa0":
        return inicio > 0 and texto[inicio - 1].isupper()
    return texto[inicio + 1] in _FECHAM_PALAVRA and not (fim < len(texto) and texto[fim].isalpha())


def _desfazer_par(par: re.Match[str]) -> str:
    """O caractere que o par codificava; todo par de ``_PAR_MOJIBAKE`` é um UTF-8 de dois bytes válido."""
    if _par_legitimo(par):
        return par.group(0)
    return bytes(_CP1252_ALTO.get(ch, ord(ch)) for ch in par.group(0)).decode("utf-8")


def desfazer_mojibake(texto: str) -> str:
    r"""Desfaz o UTF-8 que a origem gravou como windows-1252 (``"IntimaÃ§Ã£o"`` volta a ``"Intimação"``).

    Troca par a par (``Ã``/``Â`` + segundo byte), e não o texto inteiro, para
    pegar o texto misto, e repete até nada mudar (texto convertido mais de uma
    vez). Só caracteres de dois bytes; o "Ã" legítimo no fim da palavra
    (``"IRMÃ\xa0DE"``) fica, e a caixa não é adivinhada (``"ROGÃ©RIO"`` vira ``"ROGéRIO"``).
    O controle C1 que sobra sem par sai por :func:`traduzir_c1_cp1252`.

    Examples: Exemplo
        >>> desfazer_mojibake("IntimaÃ§Ã£o do Ã³rgÃ£o")
        'Intimação do órgão'
        >>> desfazer_mojibake("SÃO PAULO")
        'SÃO PAULO'
    """
    # Cada troca encurta o texto (dois caracteres viram um), e o laço para quando nada mais muda.
    while (novo := _PAR_MOJIBAKE.sub(_desfazer_par, texto)) != texto:
        texto = novo
    return traduzir_c1_cp1252(texto)


def traduzir_c1_cp1252(texto: str) -> str:
    r"""Troca os controles C1 (U+0080 a U+009F) pelos caracteres do windows-1252.

    ``"\x93x\x94"`` vira ``"“x”"``. Os códigos sem caractere no windows-1252
    (0x81, 0x8D, 0x8F, 0x90, 0x9D) ficam como vieram.
    """
    return _C1.sub(lambda achado: _C1_PARA_CP1252[achado.group()], texto)


def traduzir_c1_cp1252_utf8(dados: bytes) -> bytes:
    """Equivalente de :func:`traduzir_c1_cp1252` sobre ``dados`` em UTF-8 válido."""
    if b"\xc2" not in dados:
        return dados
    return _C1_UTF8.sub(lambda achado: _C1_UTF8_PARA_CP1252[achado.group()], dados)


@overload
def normalizar_texto(texto: str) -> str: ...


@overload
def normalizar_texto(texto: object) -> object: ...


def normalizar_texto(texto: object) -> object:
    r"""Normaliza fins de linha, espaço não separável, caracteres invisíveis e de controle.

    A fachada dos raspadores a aplica a toda tabela que sai
    (:func:`~juscraper.core.tabelas.limpar_textos`); o parser só a chama quando
    precisa do texto limpo para o ler. Traduz os controles C1
    (:func:`traduzir_c1_cp1252`), troca por ``\n`` o ``\r\n``, o ``\r``, o ``\f``
    (a quebra de página do PDF) e o ``\x0b`` (a de linha do Word), e ``\xa0`` por espaço, e remove os
    invisíveis de :data:`_SOMEM_RE`; o ``\t`` fica. Não colapsa espaços nem junta
    linhas.
    O que não for ``str`` volta sem alteração.
    """
    # Tudo o que a função troca conta como não imprimível, e o ``isprintable`` poupa o resto no texto limpo. O ``\n``,
    # que também conta e fica, sai da conta: sem isso, nenhum inteiro teor seria poupado.
    if not isinstance(texto, str) or texto.replace("\n", "").isprintable():
        return texto
    texto = traduzir_c1_cp1252(texto)
    texto = _SOMEM_RE.sub("", texto).replace("\r\n", "\n").replace("\r", "\n")
    return texto.replace("\f", "\n").replace("\x0b", "\n").replace("\xa0", " ")


def clean_document_text(text: str | None) -> str | None:
    """O texto de documento por :func:`normalizar_texto`, sem espaço nas pontas; ``None`` quando nada sobra."""
    if not text:
        return None
    cleaned = normalizar_texto(text).replace("\u2028", "\n").replace("\u2029", "\n")
    return cleaned.strip() or None


def e_codigo(valor: str) -> bool:
    """Se ``valor`` é um código de portal, só de dígitos ASCII, e não um nome (``isdigit`` sozinho aceita ``"²"``)."""
    return valor.isascii() and valor.isdigit()
