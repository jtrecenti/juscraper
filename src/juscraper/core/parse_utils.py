"""Helpers compartilhados de parsing — limpeza HTML e normalização de datas.

Consolidam lógica duplicada hoje em vários ``courts/<xx>/parse.py``:

* ``clean_html`` converte o HTML de campo curto (relator, classe) em texto numa
  linha só, com a mesma leitura de tags de ``html_para_texto``.
* ``coerce_date_columns`` extrai o loop ``pd.to_datetime(..., errors="coerce").dt.date``
  repetido em ~13 tribunais.
* ``clean_document_text`` limpa o texto bruto de documento dos agregadores
  JusBR e PDPJ, que servem a mesma API da PDPJ-CNJ.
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
  ``tests/core/test_leitura_json.py``).
* ``tabela`` monta o DataFrame das linhas e, sem linha, a busca vazia com as
  colunas dadas; ``juntar_tabelas`` junta as tabelas de várias páginas ou
  janelas de data, deixando de fora as da busca vazia.

Uso (a partir das Fases 1-4 do refactor #194)::

    from juscraper.core.parse_utils import clean_html, coerce_date_columns

A migração dos tribunais para esses helpers acontece nas issues #202–#205.
"""
from __future__ import annotations

import html
import re
from collections.abc import Iterable
from typing import TYPE_CHECKING, TypeVar, overload

import pandas as pd

from juscraper.core.exceptions import InvalidJSONResponseError

if TYPE_CHECKING:
    import requests

_Forma = TypeVar("_Forma")

# Caracteres invisíveis que separam letras de uma mesma palavra: ``"MANDADO\u200c
# \u200cDE"`` no TJES, ``"§\xad 3º"`` no TJPI. Hífen discricionário e os de
# largura zero (espaço, não-agregador e agregador).
_INVISIVEIS = ("\xad", "\u200b", "\u200c", "\u200d")

# Trechos que o navegador não mostra: comentários (o Word guarda neles o XML de
# estilos, que vira ``"Normal 0 21 false ..."`` no TJAP), o conteúdo de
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
_FIM_DE_LINHA_RE = re.compile(r"\r\n?|\n")
# Marca o fim de linha até o fim da limpeza, para que o ``\n`` do código-fonte
# e o de ``&#10;`` contem como espaço.
_SEPARADOR_DE_LINHA = "\x00"


def clean_html(text: str | None, decode_entities: bool = True) -> str | None:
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
        text = _FIM_DE_LINHA_RE.sub(_SEPARADOR_DE_LINHA, text)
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
            (keyword-only). Use para tribunais que serializam datas em formato
            ambíguo como ``DD/MM/AAAA`` — sem isso, o pandas pode interpretar o
            valor no formato americano. Default ``None`` preserva o
            comportamento de inferência do pandas (ISO e similares).

    Returns:
        O próprio ``df``.

    Examples: Exemplo
        >>> # Default: inferência do pandas (ISO e similares).
        >>> coerce_date_columns(df, ["data_julgamento"])
        >>> # Formato ambíguo DD/MM/AAAA — usar ``date_format`` explícito.
        >>> coerce_date_columns(df, ["data_julgamento"], date_format="%d/%m/%Y")
    """
    if df.empty:
        return df
    for col in cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], format=date_format, errors="coerce").dt.date
    return df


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
            outro tipo levanta o mesmo erro: para quem consome, os dois são "o
            corpo não é o JSON esperado". Sem ele, qualquer JSON passa.
        url: Endereço que vai no erro. ``None`` usa ``resposta.url``.

    Raises:
        InvalidJSONResponseError: Quando o corpo não é JSON, ou não é ``forma``.
    """
    try:
        dados = resposta.json()
    except ValueError as exc:  # ``json.JSONDecodeError`` herda de ``ValueError``
        raise InvalidJSONResponseError.da_resposta(resposta, url=url) from exc
    if not isinstance(dados, forma):
        raise InvalidJSONResponseError.da_resposta(resposta, url=url)
    return dados
