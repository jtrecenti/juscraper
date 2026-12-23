"""Helpers compartilhados de parsing: HTML, datas, texto, JSON e tabelas.

São os únicos leitores aceitos em ``src/`` para a data brasileira
(:func:`ler_data_br`, :func:`coerce_br_date_columns`; ver
``tests/core/test_datas_br.py``) e para o corpo JSON (:func:`corpo_json`,
:func:`exigir_json`; ver ``tests/core/test_leitura_json.py``).

Uso::

    from juscraper.core.parse_utils import clean_html, coerce_date_columns
"""
from __future__ import annotations

import functools
import html
import re
from collections.abc import Iterable
from datetime import date, datetime, time
from typing import TYPE_CHECKING, Any, Protocol, TypeVar, overload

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
    código-fonte vale um espaço, as demais tags somem sem deixar espaço, e
    comentários, ``<style>``, ``<script>`` e ``<title>`` saem com o conteúdo.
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
    if "<" in text:
        text = _SEM_TEXTO_RE.sub("", text)
        if preservar_quebras:
            text = text.replace("\r", _SEPARADOR_DE_LINHA).replace("\n", _SEPARADOR_DE_LINHA)
        text = _TAG_BLOCO_RE.sub(_SEPARADOR_DE_LINHA, text)
        text = _TAG_ABERTA_RE.sub("", _TAG_CELULA_RE.sub(" ", text))
    elif preservar_quebras:
        text = text.replace("\r", _SEPARADOR_DE_LINHA).replace("\n", _SEPARADOR_DE_LINHA)
    if decode_entities and "&" in text:
        text = html.unescape(text)
    text = normalizar_texto(text)
    if _SEPARADOR_DE_LINHA not in text:
        uma = " ".join(text.split())
        return [uma] if uma else []
    linhas = (" ".join(linha.split()) for linha in text.split(_SEPARADOR_DE_LINHA))
    return [linha for linha in linhas if linha]


def coerce_date_columns(
    df: pd.DataFrame,
    cols: list[str],
    *,
    date_format: str | None = None,
) -> pd.DataFrame:
    """Coage colunas para ``date`` via ``pd.to_datetime(..., errors="coerce").dt.date``.

    Mutação **in-place** + retorno; colunas ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: Nomes de coluna candidatas a normalizar.
        date_format: Formato repassado a ``pd.to_datetime`` (``"ISO8601"``,
            ``"%Y-%m-%d"``); ``None`` deixa o pandas inferir. Para ``DD/MM/AAAA``,
            use :func:`coerce_br_date_columns`.

    Returns:
        O próprio ``df``.

    Examples: Exemplo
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


def _data_br_sem_hora(texto: str) -> date | None:
    if len(texto) == 10 and texto[2] == "/" and texto[5] == "/" and texto.isascii():
        dia_s, mes_s, ano_s = texto[0:2], texto[3:5], texto[6:10]
        if dia_s.isdigit() and mes_s.isdigit() and ano_s.isdigit():
            try:
                return date(int(ano_s), int(mes_s), int(dia_s))
            except ValueError:
                return None
    return None


def ler_data_br(valor: object, *, com_hora: bool = False) -> date | None:
    """``date`` de ``DD/MM/AAAA`` estrito; ``None`` fora do formato ou em data impossível.

    Dia e mês com dois dígitos e ano com quatro: ``"1/2/2024"``, ``"01/02/24"``
    e ``"31/02/2024"`` saem ``None``. É a regra única para a data que vem de um portal.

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
    if not isinstance(valor, str):
        return None
    texto = valor.strip()
    if len(texto) == 10:
        return _data_br_sem_hora(texto)
    if not com_hora:
        return None
    lido = _data_e_hora_br(texto)
    return None if lido is None else lido[0]


def _data_e_hora_br(valor: object) -> tuple[date, time | None] | None:
    """A data e a hora (``None`` sem hora) de ``DD/MM/AAAA[ HH:MM[:SS]]`` estrito; ``None`` fora do formato."""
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

    A regra de :func:`ler_data_br`, guardando a hora; a data sem hora sai ``None``.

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

    É a regra única para a data ISO que vem de um portal (``date.fromisoformat``
    aceitaria ``20240305``).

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
    começa por ela em ISO ou em ``DD/MM/AAAA``.

    Examples: Exemplo
        >>> e_data_ausente("30/12/1899", date(1899, 12, 30))
        True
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
    """O ``marcador`` em ISO e em ``DD/MM/AAAA`` (f-string: o ``strftime("%Y")`` da glibc não completa o ano 1)."""
    return marcador.isoformat(), f"{marcador.day:02d}/{marcador.month:02d}/{marcador.year:04d}"


def esvaziar_data_ausente(df: pd.DataFrame, cols: list[str], marcador: date) -> pd.DataFrame:
    """Troca por ``None`` a data com que o backend grava a que falta.

    Um "zero" do sistema, como 01/01/1970 ou 30/12/1899; aplicada antes da
    conversão das colunas. O marcador sai vazio, igual à célula que veio sem
    data, e ``DATA_AUSENTE`` do ``parse.py`` do tribunal traz a medição dele.
    Mutação in-place + retorno; colunas ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: Colunas de data a conferir.
        marcador: A data que o backend grava no lugar da que falta.

    Returns:
        O próprio ``df``.
    """
    for col in cols:
        if col in df.columns:
            df[col] = df[col].map(lambda valor: None if e_data_ausente(valor, marcador) else valor)
    return df


def _ler_data_br_ou_nat(valor: object) -> object:
    lido = ler_data_br(valor)
    return pd.NaT if lido is None else lido


def coerce_br_date_columns(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Coage colunas ``DD/MM/AAAA`` para ``date`` com a regra estrita de :func:`ler_data_br`.

    O texto fora do formato estrito vira ``NaT``. Mutação in-place + retorno;
    colunas ausentes são ignoradas.

    Args:
        df: DataFrame alvo.
        cols: Nomes de coluna candidatas a normalizar.

    Returns:
        O próprio ``df``.
    """
    if df.empty:
        return df
    for col in cols:
        if col in df.columns:
            df[col] = pd.Series([_ler_data_br_ou_nat(valor) for valor in df[col]], index=df.index, dtype=object)
    return df


def traduzir_c1_cp1252(texto: str) -> str:
    r"""Troca os controles C1 (U+0080 a U+009F) pelos caracteres do windows-1252.

    ``"\x93x\x94"`` vira ``"“x”"``. Os códigos sem caractere no windows-1252
    (0x81, 0x8D, 0x8F, 0x90, 0x9D) ficam como vieram.
    """
    return _C1.sub(lambda achado: _C1_PARA_CP1252[achado.group()], texto)


@overload
def normalizar_texto(texto: str) -> str: ...


@overload
def normalizar_texto(texto: object) -> object: ...


def normalizar_texto(texto: object) -> object:
    r"""Normaliza fins de linha, espaço não separável e caracteres invisíveis.

    Troca ``\r\n`` e ``\r`` por ``\n`` e ``\xa0`` por espaço, e remove ``\xad``
    e os caracteres de largura zero. Não colapsa espaços nem mexe em quebras de
    linha. Para texto corrido; colunas ``*_html`` e ``*_rtf`` ficam como vieram.
    O que não for ``str`` volta sem alteração.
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
    """Aplica :func:`normalizar_texto` às ``colunas`` de ``df``; mutação in-place + retorno, ausentes ignoradas."""
    for coluna in colunas:
        if coluna in df.columns:
            df[coluna] = df[coluna].map(normalizar_texto)
    return df


def clean_document_text(text: str | None) -> str | None:
    """Limpa o texto bruto de documento da API da PDPJ; ``None`` quando vazio ou só espaço."""
    if not text:
        return None
    cleaned = normalizar_texto(text.replace("\x00", "").replace("\x1a", ""))
    cleaned = cleaned.replace("\u2028", "\n").replace("\u2029", "\n")
    return cleaned.strip() or None


def tabela(linhas: list[dict], colunas: Iterable[str]) -> pd.DataFrame:
    """DataFrame das linhas; sem linha, vazio com ``colunas`` (as da busca vazia)."""
    return pd.DataFrame(linhas) if linhas else pd.DataFrame(columns=list(colunas))


def juntar_tabelas(tabelas: Iterable[pd.DataFrame], vazia: pd.DataFrame) -> pd.DataFrame:
    """Junta as tabelas com linhas (a vazia mudaria tipo e ordem das colunas); sem nenhuma, devolve ``vazia``."""
    cheias = [tabela for tabela in tabelas if not tabela.empty]
    return pd.concat(cheias, ignore_index=True) if cheias else vazia


class RespostaComJson(Protocol):
    """Resposta HTTP capaz de decodificar o corpo JSON."""

    def json(self) -> object:
        """Decodifica o corpo JSON da resposta."""


def corpo_json(resposta: RespostaComJson) -> object:
    """O corpo JSON decodificado da ``resposta``; ``None`` quando ele não é JSON.

    Para passar a :func:`~juscraper.utils.pagination.exigir_pagina`, que recusa
    o ``None`` com tribunal, página e URL.
    """
    try:
        return resposta.json()
    except ValueError:  # ``json.JSONDecodeError`` herda de ``ValueError``
        return None


def corpo_json_objeto(resposta: requests.Response) -> dict[str, Any]:
    """O corpo JSON da ``resposta`` quando ele é um objeto; ``{}`` no resto, para ler um campo com ``.get``."""
    corpo = corpo_json(resposta)
    return corpo if isinstance(corpo, dict) else {}


@overload
def exigir_json(resposta: requests.Response, *, url: str | None = None) -> object: ...


@overload
def exigir_json(resposta: requests.Response, forma: type[_Forma], *, url: str | None = None) -> _Forma: ...


def exigir_json(resposta: requests.Response, forma: type = object, *, url: str | None = None) -> object:
    """O corpo JSON decodificado da ``resposta``; o que não é JSON levanta com contexto.

    Para o corpo que precisa ser JSON e não ganha nova tentativa.

    Args:
        resposta: A resposta a ler.
        forma: Tipo exigido do topo do JSON (``dict``, ``list``); o de outro
            tipo levanta com ``forma_errada=True``. Sem ele, qualquer JSON passa.
        url: Endereço que vai no erro. ``None`` usa ``resposta.url``.

    Raises:
        InvalidJSONResponseError: Com URL, status e começo do corpo, quando o corpo não é JSON ou não é ``forma``.
    """
    try:
        dados = resposta.json()
    except ValueError as exc:  # ``json.JSONDecodeError`` herda de ``ValueError``
        raise InvalidJSONResponseError.da_resposta(resposta, url=url) from exc
    if not isinstance(dados, forma):
        raise InvalidJSONResponseError.fora_da_forma(resposta, url=url)
    return dados
