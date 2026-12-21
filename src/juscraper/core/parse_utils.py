"""Helpers compartilhados de parsing — limpeza HTML e normalização de datas.

Consolidam lógica duplicada hoje em vários ``courts/<xx>/parse.py``:

* ``clean_html`` converte o HTML de campo curto (relator, classe) em texto numa
  linha só, com a mesma leitura de tags de ``html_para_texto``.
* ``coerce_date_columns`` extrai o loop ``pd.to_datetime(..., errors="coerce").dt.date``
  repetido em ~13 tribunais.
* ``ler_data_br`` lê ``DD/MM/AAAA`` (com hora opcional) de forma estrita, e
  ``coerce_br_date_columns`` aplica a mesma regra às colunas do DataFrame. São
  o único leitor de data brasileira vinda dos portais; ``strptime`` e
  ``pd.to_datetime`` com ``"%d/%m/%Y"``, tupla de formatos com ele e
  ``dayfirst=True`` fora deles não são aceitos em ``src/`` (ver
  ``tests/core/test_datas_br.py``).
* ``esvaziar_data_ausente`` troca por ``None`` a data com que o backend grava a
  que falta, para ela sair como a célula sem data (``docs/_dev/datas.md`` >
  **Data ausente na saída**).
* ``clean_document_text`` limpa o texto bruto de documento dos agregadores
  JusBR e PDPJ, que servem a mesma API da PDPJ-CNJ.
* ``traduzir_c1_cp1252`` troca os caracteres de controle C1 (U+0080 a U+009F)
  pelos do windows-1252 que eles representam, nos portais que mandam aspas e
  travessões do windows-1252 dentro de texto lido como latin-1 ou UTF-8.
* ``desfazer_mojibake`` desfaz o UTF-8 que a origem gravou como windows-1252
  (``"IntimaÃ§Ã£o"``), nas duas abas de processos do STM.
* ``normalizar_texto`` e ``normalizar_colunas_texto`` tiram do texto corrido
  (ementa, decisão, inteiro teor) os caracteres que atrapalham a busca, sem
  mexer em quebras de linha nem em espaços.
* ``html_para_texto`` converte HTML de texto longo (ementa, inteiro teor) em
  texto com um parágrafo por linha, para os campos em que ``clean_html``, que
  põe tudo numa linha só, perderia a estrutura.
* ``corpo_json`` decodifica o corpo JSON de uma resposta, com ``None`` no
  lugar do que não é JSON, para a conferência do tipo da página
  (``exigir_pagina``) levantar com página e URL; ``exigir_json`` decodifica
  e levanta ``InvalidJSONResponseError`` com a URL e o começo do corpo.
  Fora deles, ``.json()`` cru não é aceito em ``src/`` (ver
  ``tests/core/test_leitura_json.py``). ``corpo_json_objeto`` devolve o corpo
  só quando ele é um objeto JSON, e ``{}`` no resto, para ler com ``.get`` um
  campo opcional do envelope.
* ``tabela`` monta o DataFrame das linhas e, sem linha, a busca vazia com as
  colunas dadas; ``juntar_tabelas`` junta as tabelas de várias páginas ou
  janelas de data, deixando de fora as da busca vazia.

Uso (a partir das Fases 1-4 do refactor #194)::

    from juscraper.core.parse_utils import clean_html, coerce_date_columns

A migração dos tribunais para esses helpers acontece nas issues #202–#205.
"""
from __future__ import annotations

import functools
import html
import re
from collections.abc import Iterable
from datetime import date, datetime, time
from typing import TYPE_CHECKING, Any, TypeVar, overload

import pandas as pd

from juscraper.core.exceptions import InvalidJSONResponseError

if TYPE_CHECKING:
    import requests

_Forma = TypeVar("_Forma")

# Caracteres invisíveis que separam letras de uma mesma palavra: ``"MANDADO\u200c
# \u200cDE"`` no TJES, ``"§\xad 3º"`` no TJPI. Hífen discricionário e os de
# largura zero (espaço, não-agregador e agregador).
_INVISIVEIS = ("\xad", "\u200b", "\u200c", "\u200d")

# Caractere de controle C1 -> o caractere do windows-1252 com o mesmo byte
# (ver :func:`traduzir_c1_cp1252`).
_C1_PARA_CP1252 = {
    chr(byte): bytes([byte]).decode("cp1252")
    for byte in range(0x80, 0xA0)
    if byte not in (0x81, 0x8D, 0x8F, 0x90, 0x9D)
}
# Só o trecho com controle C1 passa pelo mapa: o ``str.translate`` consultaria o
# mapa a cada caractere da página depois do primeiro acento.
_C1 = re.compile(f"[{''.join(_C1_PARA_CP1252)}]")

# Trechos que o navegador não mostra: comentários (o Word guarda neles o XML de
# estilos, que virava ``"Normal 0 21 false ..."`` no TJAP), o conteúdo de
# ``<style>``, ``<script>`` e ``<title>`` (``"p{text-align: justify;}"`` no
# TJRN) e a tag cortada no fim do texto (``'<p dir="ltr" s...'``). Sem o
# fechamento, o comentário e esses blocos valem até o fim, como no navegador.
_SEM_TEXTO_RE = re.compile(
    r"<!--.*?(?:-->|\Z)|<(style|script|title)\b[^>]*>.*?(?:</\1\s*>|\Z)|<[a-zA-Z/][^<>\n]*\Z",
    re.DOTALL | re.IGNORECASE,
)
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
# Só ``<`` seguido de letra, ``/`` ou ``!`` abre tag: ``"(<18 anos)"`` fica.
_TAG_ABERTA_RE = re.compile(r"<[a-zA-Z/!][^<>]*>")
# Marca o fim de linha até o fim da limpeza, para que o ``\n`` do código-fonte
# e o de ``&#10;`` contem como espaço.
_SEPARADOR_DE_LINHA = "\x00"


def clean_html(text: str | None, *, decode_entities: bool = True) -> str | None:
    r"""Converte HTML de campo curto (nome, classe, relator) em texto numa linha só.

    Lê o HTML como :func:`html_para_texto` (a tag inline some sem deixar
    espaço; comentários e ``<style>`` saem com o conteúdo) e junta com espaço
    as linhas que ela separaria.

    Args:
        text: Conteúdo bruto. ``None``/string vazia são retornados sem alteração.
        decode_entities: Se ``True`` (default), decodifica todas as entidades
            HTML5 via ``html.unescape`` — nomeadas (``&Aacute;``, ``&amp;``,
            ``&copy;``, ``&hellip;``, ...) e numéricas (``&#193;``, ``&#xC1;``).
            Se ``False``, as entidades ficam como vieram. Nos dois casos, o
            ``\xa0`` vira espaço e os caracteres invisíveis saem
            (:func:`normalizar_texto`).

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

    Para ementa e inteiro teor que chegam em HTML. ``<br>`` e as tags de bloco
    (``<p>``, ``<div>``, ``<li>``, ``<h3>``...) viram ``\n``. Como no
    navegador, a quebra de linha do código-fonte (e a de ``&#10;``) vale um
    espaço, as demais tags somem sem deixar espaço, ``<`` que não abre tag
    (``"<18 anos"``) fica, e comentários, ``<style>``, ``<script>`` e
    ``<title>`` saem com o conteúdo.

    Depois de decodificar as entidades, o texto passa por
    :func:`normalizar_texto`. Os espaços seguidos viram um só, as pontas de
    cada linha são aparadas e as linhas vazias saem.

    Nomes, classes e outros campos curtos continuam com :func:`clean_html`,
    que lê o HTML do mesmo jeito e põe tudo numa linha só.

    Args:
        text: HTML bruto. ``None``/string vazia são retornados sem alteração.
        preservar_quebras: Se ``True``, a quebra de linha do texto também
            separa linhas, como ``<br>``. Para o texto que o portal exibe com
            ``white-space: pre-line`` (TJSC) e o texto com marcação esparsa
            (``<em>``, ``<br/>``) entre parágrafos separados por ``\n`` (TJMT).

    Returns:
        O texto com um parágrafo por linha (vazio sem texto no HTML), ou o input quando vazio/``None``.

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
    text = _SEM_TEXTO_RE.sub("", text)
    if preservar_quebras:
        text = text.replace("\r", _SEPARADOR_DE_LINHA).replace("\n", _SEPARADOR_DE_LINHA)
    text = _TAG_BLOCO_RE.sub(_SEPARADOR_DE_LINHA, text)
    text = _TAG_ABERTA_RE.sub("", _TAG_CELULA_RE.sub(" ", text))
    if decode_entities:
        text = html.unescape(text)
    text = normalizar_texto(text)
    linhas = (" ".join(linha.split()) for linha in text.split(_SEPARADOR_DE_LINHA))
    return [linha for linha in linhas if linha]


def coerce_date_columns(
    df: pd.DataFrame,
    cols: list[str],
    *,
    date_format: str | None = None,
) -> pd.DataFrame:
    """Coage colunas para ``date`` via ``pd.to_datetime(..., errors="coerce").dt.date``.

    Mutação **in-place** + retorno (padrão pandas para encadeamento). Colunas
    ausentes em ``df`` são ignoradas silenciosamente. ``df`` vazio retorna direto.

    Args:
        df: DataFrame alvo.
        cols: Nomes de coluna candidatas a normalizar.
        date_format: Formato strptime explícito repassado a ``pd.to_datetime``
            (keyword-only), como ``"ISO8601"`` ou ``"%Y-%m-%d"``. Para
            ``DD/MM/AAAA`` use :func:`coerce_br_date_columns`, que aplica a
            regra estrita de :func:`ler_data_br`. Default ``None`` preserva o
            comportamento de inferência do pandas (ISO e similares).

    Returns:
        O próprio ``df``.

    Examples: Exemplo
        >>> # Default: inferência do pandas (ISO e similares).
        >>> coerce_date_columns(df, ["data_julgamento"])
        >>> # Formato explícito; DD/MM/AAAA vai por ``coerce_br_date_columns``.
        >>> coerce_date_columns(df, ["data_julgamento"], date_format="%Y-%m-%d")
    """
    if df.empty:
        return df
    for col in cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], format=date_format, errors="coerce").dt.date
    return df


FORMATO_DATA_BR = "%d/%m/%Y"
"""Formato ``strftime`` de ``DD/MM/AAAA``: o que os portais exibem e o que os backends eSAJ esperam."""

_DATA_BR_RE = re.compile(
    r"(?P<dia>\d{2})/(?P<mes>\d{2})/(?P<ano>\d{4})"
    r"(?:\s+(?P<hora>\d{2}):(?P<minuto>\d{2})(?::(?P<segundo>\d{2}))?)?",
    re.ASCII,  # ``\d`` só de 0 a 9: "２４/０９/２０２５" fica de fora
)


def ler_data_br(valor: object, *, com_hora: bool = False) -> date | None:
    """``date`` de ``DD/MM/AAAA`` estrito; ``None`` fora do formato ou em data impossível.

    Dia e mês com dois dígitos e ano com quatro: ``"1/2/2024"`` e
    ``"01/02/24"`` saem ``None``, assim como ``"31/02/2024"``. Espaço nas
    pontas é ignorado. É a regra única para a data que vem de um portal; o
    ``strptime`` aceitaria dia e mês com um dígito, e o ``split("/")``, ano
    com dois.

    Args:
        valor: Texto da data; o que não for ``str`` sai ``None``.
        com_hora: Aceita também ``DD/MM/AAAA HH:MM`` e ``DD/MM/AAAA HH:MM:SS``,
            com a hora conferida e descartada.

    Returns:
        A data, ou ``None``.

    Examples: Exemplo
        >>> ler_data_br("24/09/2025")
        datetime.date(2025, 9, 24)
        >>> ler_data_br("24/09/2025 15:10:17", com_hora=True)
        datetime.date(2025, 9, 24)
        >>> ler_data_br("1/2/24") is None
        True
    """
    lido = _data_e_hora_br(valor)
    if lido is None:
        return None
    dia, hora = lido
    return dia if hora is None or com_hora else None


def _data_e_hora_br(valor: object) -> tuple[date, time | None] | None:
    """A data e a hora (``None`` sem hora) de ``DD/MM/AAAA[ HH:MM[:SS]]`` estrito; ``None`` fora do formato.

    A leitura única de :func:`ler_data_br` e :func:`ler_data_hora_br`: a data
    ou a hora impossível também sai ``None``.
    """
    achado = _DATA_BR_RE.fullmatch(valor.strip()) if isinstance(valor, str) else None
    if achado is None:
        return None
    try:
        dia = date(int(achado["ano"]), int(achado["mes"]), int(achado["dia"]))
        if achado["hora"] is None:
            return dia, None
        return dia, time(int(achado["hora"]), int(achado["minuto"]), int(achado["segundo"] or 0))
    except ValueError:
        return None


def ler_data_hora_br(valor: object) -> datetime | None:
    """``datetime`` de ``DD/MM/AAAA HH:MM`` ou ``DD/MM/AAAA HH:MM:SS`` estrito; ``None`` fora do formato.

    A regra de :func:`ler_data_br`, guardando a hora: a data sem hora, a data
    ou a hora impossível (``"31/02/2024 10:00"``, ``"01/02/2024 25:00"``) e
    o dígito fora de 0-9 saem ``None``. É a leitura da data com hora que vem
    de um portal (a autuação e as movimentações do STM).

    Examples: Exemplo
        >>> ler_data_hora_br("24/09/2025 15:10:17")
        datetime.datetime(2025, 9, 24, 15, 10, 17)
        >>> ler_data_hora_br("24/09/2025") is None
        True
    """
    dia, hora = _data_e_hora_br(valor) or (None, None)
    # Hora local do portal, sem fuso, como as demais datas lidas dos tribunais.
    return None if dia is None or hora is None else datetime.combine(dia, hora)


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

    O espaço sem quebra depois de letra maiúscula é o "Ã" do fim da palavra
    (o mojibake dele, o ``à``, não vem em palavra maiúscula). Aspas e
    reticências seguidas de algo que não é letra fecham a palavra (o
    ``"ANTÃ”NIO"``, com letra depois, é o ``Ô``).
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

    Troca cada par ``Ã``/``Â`` + segundo byte que volta a um caractere UTF-8
    válido, e não o texto inteiro, para pegar o texto misto (``"alteração do
    Ã³rgÃ£o"``), em que a conversão do texto todo falharia no ``ç`` legítimo.
    Repete até cinco vezes, para o texto convertido mais de uma vez
    (``"deliberaÃ\x83Â§Ã\x83Â£o"``); só os caracteres de dois bytes, e não
    os de três (``"â€œ"``, as aspas curvas), que a dupla conversão deixaria
    sem volta. O controle C1 solto, fora de um par, fica como veio, e o "Ã"
    legítimo seguido de espaço sem quebra, aspas ou reticências no fim da
    palavra (``"IRMÃ\xa0DE"``, ``"“MAÇÔ``) também. A caixa não é adivinhada: o texto que a origem passou a
    maiúsculas depois do mojibake (``"ROGÃ©RIO"``) volta com a letra que o
    par codificava (``"ROGéRIO"``).

    Examples: Exemplo
        >>> desfazer_mojibake("IntimaÃ§Ã£o do Ã³rgÃ£o")
        'Intimação do órgão'
        >>> desfazer_mojibake("SÃO PAULO")
        'SÃO PAULO'
    """
    # Cada troca encurta o texto (dois caracteres viram um), e o laço para quando nada mais muda.
    while (novo := _PAR_MOJIBAKE.sub(_desfazer_par, texto)) != texto:
        texto = novo
    return texto


_DATA_ISO_RE = re.compile(r"(?P<ano>\d{4})-(?P<mes>\d{2})-(?P<dia>\d{2})", re.ASCII)


def ler_data_iso(valor: object) -> date | None:
    """``date`` de ``AAAA-MM-DD`` estrito; ``None`` fora do formato ou em data impossível.

    É a regra única para a data ISO que vem de um portal (a data do item que a
    divisão por data confere com a janela). O ``date.fromisoformat`` aceitaria
    também ``20240305`` e ``2024-W10-2``.

    Examples: Exemplo
        >>> ler_data_iso("2024-03-05")
        datetime.date(2024, 3, 5)
        >>> ler_data_iso("20240305") is None
        True
    """
    achado = _DATA_ISO_RE.fullmatch(valor.strip()) if isinstance(valor, str) else None
    if achado is None:
        return None
    try:
        return date(int(achado["ano"]), int(achado["mes"]), int(achado["dia"]))
    except ValueError:
        return None


def e_data_ausente(valor: object, marcador: date) -> bool:
    """``valor`` é o ``marcador``: a data com que o backend grava a que falta.

    Reconhece a data (``date``, ``datetime``, ``pd.Timestamp``) e o texto que
    começa por ela em ISO (``"1970-01-01"``, ``"1970-01-01T00:00:00Z"``) ou em
    ``DD/MM/AAAA`` (``"30/12/1899"``).

    Examples: Exemplo
        >>> e_data_ausente("0001-01-01T00:00:00", date(1, 1, 1))
        True
        >>> e_data_ausente("30/12/1899", date(1899, 12, 30))
        True
        >>> e_data_ausente("2024-01-01", date(1970, 1, 1))
        False
    """
    if isinstance(valor, datetime):  # também pd.Timestamp; o NaT não é igual a data nenhuma
        return valor.date() == marcador
    if isinstance(valor, date):
        return valor == marcador
    if isinstance(valor, str):
        return valor.strip().startswith(_prefixos(marcador))
    return False


@functools.cache
def _prefixos(marcador: date) -> tuple[str, str]:
    """O ``marcador`` em ISO e em ``DD/MM/AAAA``.

    O ``strftime("%Y")`` não completa com zeros o ano 1 na glibc (``"1"``, e
    não ``"0001"``): por isso o f-string.
    """
    return marcador.isoformat(), f"{marcador.day:02d}/{marcador.month:02d}/{marcador.year:04d}"


def esvaziar_data_ausente(df: pd.DataFrame, cols: list[str], marcador: date) -> pd.DataFrame:
    """Troca por ``None`` a data com que o backend grava a que falta.

    Vários backends não deixam a data vazia: gravam no lugar um "zero" do
    sistema, como 01/01/1970 (época Unix) ou 30/12/1899 (o zero do Delphi e
    do OLE). Quem analisa os dados tomaria esse valor por uma data real. Aplicada antes da conversão das colunas, faz o
    marcador sair igual à célula que veio sem data, sem aviso por linha. A
    regra, os marcadores medidos e os limites estão em ``docs/_dev/datas.md``
    > **Data ausente na saída**.

    Mutação in-place + retorno; colunas ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: Colunas de data a conferir.
        marcador: A data que o backend grava no lugar da que falta, medida ao vivo.

    Returns:
        O próprio ``df``.
    """
    for col in cols:
        if col in df.columns:
            df[col] = df[col].map(lambda valor: None if e_data_ausente(valor, marcador) else valor)
    return df


def coerce_br_date_columns(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Coage colunas ``DD/MM/AAAA`` para ``date`` com a regra estrita de :func:`ler_data_br`.

    Como :func:`coerce_date_columns` com ``date_format="%d/%m/%Y"``, mas o
    texto fora do formato estrito (``"1/2/2024"``) vira ``NaT``, e não uma
    data. Célula vazia segue ``NaT``. Mutação in-place + retorno; colunas
    ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: Nomes de coluna candidatas a normalizar.

    Returns:
        O próprio ``df``.
    """
    for col in cols:
        if col in df.columns:
            df[col] = df[col].map(ler_data_br)
    return coerce_date_columns(df, cols)


def traduzir_c1_cp1252(texto: str) -> str:
    r"""Troca os controles C1 (U+0080 a U+009F) pelos caracteres do windows-1252.

    Serve ao HTML de portal que põe no texto os códigos do windows-1252 (aspas
    curvas, travessão, reticências) como caracteres de controle: ``"\x93x\x94"``
    vira ``"“x”"``. Em texto sem esses controles, devolve o mesmo texto. Os
    códigos 0x81, 0x8D, 0x8F, 0x90 e 0x9D, sem caractere no windows-1252,
    ficam como vieram.
    """
    return _C1.sub(lambda achado: _C1_PARA_CP1252[achado.group()], texto)


@overload
def normalizar_texto(texto: str) -> str: ...


@overload
def normalizar_texto(texto: object) -> object: ...


def normalizar_texto(texto: object) -> object:
    r"""Normaliza fins de linha, espaço não separável e caracteres invisíveis.

    Troca ``\r\n`` e ``\r`` por ``\n`` e ``\xa0`` por espaço comum, e remove
    o hífen discricionário (``\xad``) e os caracteres de largura zero
    (``\u200b``, ``\u200c`` e ``\u200d``). Uma busca por ``"art. 14"`` passa a
    achar o texto que o tribunal escreveu ``"art.\xa014"``.

    Não colapsa espaços, não remove tabulações e preserva as quebras de
    linha, que separam os parágrafos. Serve a colunas de texto corrido; as
    colunas só de HTML ou RTF (``*_html``, ``*_rtf``) devem ficar como vieram.

    Args:
        texto: Valor da coluna. O que não for ``str`` (``None``, ``NaN``,
            números) volta sem alteração.

    Returns:
        O texto normalizado, ou o próprio valor quando não é ``str``.
    """
    if not isinstance(texto, str):
        return texto
    texto = texto.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    # ``replace`` em sequência sai bem mais barato que ``translate`` em texto
    # acentuado, e não aloca nada quando o caractere não aparece.
    for invisivel in _INVISIVEIS:
        texto = texto.replace(invisivel, "")
    return texto


def normalizar_colunas_texto(df: pd.DataFrame, colunas: Iterable[str]) -> pd.DataFrame:
    """Aplica :func:`normalizar_texto` às colunas de texto corrido de ``df``.

    Mutação **in-place** + retorno, como :func:`coerce_date_columns`. Colunas
    ausentes em ``df`` são ignoradas; valores que não são ``str`` ficam como
    estão.

    Args:
        df: DataFrame alvo.
        colunas: Nomes das colunas de texto corrido.

    Returns:
        O próprio ``df``.
    """
    for coluna in colunas:
        if coluna in df.columns:
            df[coluna] = df[coluna].map(normalizar_texto)
    return df


def clean_document_text(text: str | None) -> str | None:
    """Remove caracteres de controle e normaliza quebras de linha e espaços do texto bruto.

    Args:
        text: Texto como a API devolveu.

    Returns:
        O texto limpo, ou ``None`` quando a entrada é ``None``, vazia ou só tem
            espaço: documento sem texto aproveitável sai igual nos dois agregadores.
    """
    if not text:
        return None
    cleaned = normalizar_texto(text.replace("\x00", "").replace("\x1a", ""))
    cleaned = cleaned.replace("\u2028", "\n").replace("\u2029", "\n")
    return cleaned.strip() or None


def tabela(linhas: list[dict], colunas: Iterable[str]) -> pd.DataFrame:
    """DataFrame das linhas; sem linha, vazio com ``colunas``.

    Para o parser cujas colunas saem das chaves de cada linha (as do backend ou
    dos rótulos do portal): sem linha, não há de onde lê-las, e ``colunas`` são
    as que a busca vazia traz.
    """
    return pd.DataFrame(linhas) if linhas else pd.DataFrame(columns=list(colunas))


def juntar_tabelas(tabelas: Iterable[pd.DataFrame], vazia: pd.DataFrame) -> pd.DataFrame:
    """Junta as tabelas com linhas; sem nenhuma, devolve ``vazia``.

    A tabela sem linhas, a da busca vazia, fica de fora: as colunas dela, todas
    ``object`` e numa ordem fixa, mudariam o tipo e a ordem das colunas das demais.
    """
    cheias = [tabela for tabela in tabelas if not tabela.empty]
    return pd.concat(cheias, ignore_index=True) if cheias else vazia


def corpo_json(resposta: requests.Response) -> object:
    """O corpo JSON decodificado da ``resposta``; ``None`` quando ele não é JSON.

    Para ler a resposta uma vez só e passá-la a
    :func:`~juscraper.utils.pagination.exigir_pagina`: o corpo que não é JSON
    (página de manutenção, HTML do proxy ou do CloudFront) chega como ``None``,
    que o reconhecedor da página recusa, e o erro sai com tribunal, página e
    URL em vez do ``JSONDecodeError`` sem contexto.
    """
    try:
        return resposta.json()
    except ValueError:  # ``json.JSONDecodeError`` herda de ``ValueError``
        return None


def corpo_json_objeto(resposta: requests.Response) -> dict[str, Any]:
    """O corpo JSON da ``resposta`` quando ele é um objeto; ``{}`` no resto.

    Para ler com ``.get`` um campo opcional do envelope, como a mensagem de um
    400, 403 ou 404 ou o ``access_token`` do SSO: o corpo que não é JSON, ou que
    é lista ou valor solto, vira ``{}``, e o campo sai ``None``.
    """
    corpo = corpo_json(resposta)
    return corpo if isinstance(corpo, dict) else {}


@overload
def exigir_json(resposta: requests.Response, *, url: str | None = None) -> object: ...


@overload
def exigir_json(resposta: requests.Response, forma: type[_Forma], *, url: str | None = None) -> _Forma: ...


def exigir_json(resposta: requests.Response, forma: type = object, *, url: str | None = None) -> object:
    """O corpo JSON decodificado da ``resposta``; o que não é JSON levanta com contexto.

    Para o corpo que precisa ser JSON e não ganha nova tentativa: a resposta
    de um perfil com ``expect_json`` (já conferida, e lida aqui pela segunda
    vez, do corpo em memória) ou a de um endpoint em que um 200 sem JSON não
    é transitório. No lugar do ``requests.JSONDecodeError`` sem contexto, sai
    ``InvalidJSONResponseError`` com a URL, o status, o ``Content-Type`` e o
    começo do corpo.

    Args:
        resposta: A resposta a ler.
        forma: Tipo exigido do topo do JSON (``dict``, ``list``). O JSON de
            outro tipo levanta o mesmo erro, com ``forma_errada=True`` e a
            mensagem de JSON fora da forma esperada. Sem ele, qualquer JSON
            passa.
        url: Endereço que vai no erro. ``None`` usa ``resposta.url``.

    Raises:
        InvalidJSONResponseError: Quando o corpo não é JSON, ou não é ``forma``.
    """
    try:
        dados = resposta.json()
    except ValueError as exc:  # ``json.JSONDecodeError`` herda de ``ValueError``
        raise InvalidJSONResponseError.da_resposta(resposta, url=url) from exc
    if not isinstance(dados, forma):
        raise InvalidJSONResponseError.fora_da_forma(resposta, url=url)
    return dados
