"""Lê as listas de decisões do TJMG que não são a de acórdãos: a página de cada uma tem o mesmo formato.

São as monocráticas, as da Vice-Presidência, as das turmas recursais e as
sentenças. O texto só vem na lista das duas primeiras; nas outras, cada
resultado traz o identificador de um arquivo (:mod:`.documento`).
"""
from __future__ import annotations

import re
from collections.abc import Sequence

from juscraper.common.cnj import CNJ_FORMATADO_RE, format_cnj
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import clean_html, html_para_texto
from juscraper.core.html import HtmlElement, css_first, inner_html, parse_html
from juscraper.core.tabelas import coerce_br_date_columns, sem_repetidos
from juscraper.schemas.cjsg import TipoDaDecisao, tipo_pelo_comeco
from juscraper.utils.pagination.contagem import AvisoVazio

from .acervos import ACERVOS
from .parse import INICIO_DO_ACORDAO

_BASE_POR_ROTA = {acervo.rota: base for base, acervo in ACERVOS.items()}

# O campo oculto do termo, que nem a lista de acórdãos nem o formulário dela têm.
_MARCA = 'name="palavrasConsulta"'
_ROTA_RE = re.compile(r'<form method="GET" action="(\w+\.do)"', re.IGNORECASE)
_TOTAL_RE = re.compile(r"Listando documentos de.{0,120}?do total de\s*<b>(\d+)</b>", re.DOTALL)
_INICIO_RE = re.compile(r"Listando documentos de\s*<b>(\d+)</b>")
_AVISO_VAZIO = AvisoVazio(("div.titulo",), ("Nenhum registro foi encontrado",))

_INTERNO_RE = re.compile(r'padding-left: 10px;">\s*([^<]+?)\s*<')
_NUMERO_RE = re.compile(r'padding-right: 10px">\s*([^<]+?)\s*<')
_MAGISTRADO_RE = re.compile(r"<b>(?:Relator|Vice-Presidente|Ju&iacute;z|Juíz):</b>([^<]*)")
_DECISAO_RE = re.compile(r"<b>Data da decis(?:&atilde;|ã)o:\s*</b>\s*(\d{2}/\d{2}/\d{4})")
_PUBLICACAO_RE = re.compile(r"<b>Data da publica(?:&ccedil;&atilde;|çã)o:\s*</b>\s*(\d{2}/\d{2}/\d{4})")
_ARQUIVO_RE = re.compile(
    r"download(?:Arquivo|DocumentoPJe)\(([^)]*)\)[^>]*>(?:\s*<img[^>]*title=\"([^\"]*)\")?"
    r"|<img[^>]*title=\"([^\"]*)\"[^>]*downloadArquivo\(([^)]*)\)"
)
# A ordem da decisão no processo, "(1)", que o número interno das monocráticas traz no fim.
_ORDEM_RE = re.compile(r"\(\d+\)$")

_COLUNAS_CJSG = [
    "processo", "processo_interno", "relator", "data_julgamento", "data_publicacao",
    "ementa", "inteiro_teor", "tipo_documento", "id_acordao", "base", "instancia",
    "tipo_decisao",
]
_COLUNAS_CJPG = [
    "processo", "processo_interno", "data_julgamento", "data_publicacao", "classe", "assunto",
    "orgao_julgador", "relator", "inteiro_teor", "tipo_documento", "id_sentenca",
]


def e_lista_de_decisoes(html: str) -> bool:
    """Se a página é de uma destas listas, e não a de acórdãos."""
    return _MARCA in html


def base_da_pagina(html: str) -> str | None:
    """A base da lista, pela rota do formulário da página; ``None`` se ela não traz nenhuma das conhecidas."""
    rotas = (_BASE_POR_ROTA.get(rota) for rota in _ROTA_RE.findall(html))
    return next((base for base in rotas if base), None)


def total_da_lista(html: str) -> int | None:
    """O total que a página informa: ``0`` no aviso de nenhum registro, ``None`` sem contagem."""
    if m := _TOTAL_RE.search(html):
        return int(m.group(1))
    return 0 if _AVISO_VAZIO.presente(html) else None


def inicio_da_lista(html: str) -> int | None:
    """A posição do primeiro resultado da página, ``11`` na segunda de dez em dez; ``None`` sem a lista."""
    m = _INICIO_RE.search(html)
    return int(m.group(1)) if m else None


def _blocos(html: str) -> list[str]:
    return html.split(INICIO_DO_ACORDAO)[1:]


def _arquivos(bloco: str) -> list[tuple[str, str | None]]:
    """``(identificador, tipo)`` de cada arquivo do resultado, como ``("1-42749679-6049ce21...", "Sentença")``.

    Nas turmas recursais, parte dos resultados até 2018 traz o voto e a ata em arquivos separados.
    """
    achados: dict[str, str | None] = {}
    for m in _ARQUIVO_RE.finditer(bloco):
        argumentos, tipo = m.group(1) or m.group(4), m.group(2) or m.group(3)
        achados.setdefault("-".join(re.findall(r"'([^']*)'", argumentos)), clean_html(tipo) if tipo else None)
    return list(achados.items())


def itens_da_lista(html: str) -> tuple[int, tuple[str | None, ...]] | None:
    """Quantas decisões a página traz e o identificador de cada uma; ``None`` se ela não é a lista.

    O identificador é o do primeiro arquivo; sem ele, o número interno com a ordem da
    decisão no processo, ``1.0000.24.179035-1/001(1)``.
    """
    blocos = _blocos(html)
    if not blocos:
        return (0, ()) if _AVISO_VAZIO.presente(html) else None
    return len(blocos), tuple(
        next((chave for chave, _ in _arquivos(bloco)), None) or _primeiro(_INTERNO_RE, bloco) for bloco in blocos
    )


def _primeiro(padrao: re.Pattern[str], bloco: str) -> str | None:
    m = padrao.search(bloco)
    return (clean_html(m.group(1)) or None) if m else None


def _processo(bloco: str) -> str | None:
    """O CNJ do resultado.

    Parte dos números das turmas recursais do PJe vem sem a máscara e sem os
    zeros à esquerda (``2966564720188130105``).
    """
    numero = _primeiro(_NUMERO_RE, bloco)
    if numero is None or CNJ_FORMATADO_RE.fullmatch(numero):
        return numero
    if numero.isdigit() and 14 <= len(numero) <= 20:
        return format_cnj(numero.zfill(20), strict=False)
    return numero


def _texto(bloco: str) -> str | None:
    """O texto da decisão, que só as monocráticas e a Vice-Presidência trazem na lista."""
    corpo: HtmlElement | None = css_first(parse_html(INICIO_DO_ACORDAO + bloco), 'div.corpo[style*="justify"]')
    return html_para_texto(inner_html(corpo)) if corpo is not None else None


def _ler_bloco(bloco: str) -> list[dict[str, str | None]]:
    """As linhas de um resultado: uma por arquivo, ou uma só, com o texto, quando ele não tem arquivo."""
    interno = _primeiro(_INTERNO_RE, bloco)
    arquivos: Sequence[tuple[str | None, str | None]] = _arquivos(bloco)
    comum = {
        "processo": _processo(bloco),
        "processo_interno": _ORDEM_RE.sub("", interno) if interno else None,
        "relator": _primeiro(_MAGISTRADO_RE, bloco),
        "data_julgamento": _primeiro(_DECISAO_RE, bloco),
        "data_publicacao": _primeiro(_PUBLICACAO_RE, bloco),
        "inteiro_teor": None if arquivos else _texto(bloco),
    }
    return [{**comum, "id": chave, "tipo_documento": tipo} for chave, tipo in arquivos or [(None, None)]]


def _linhas(html: str) -> list[dict[str, str | None]]:
    return [linha for bloco in _blocos(html) for linha in _ler_bloco(bloco)]


def _tabela(linhas: list[dict[str, str | None]], colunas: list[str]) -> pd.DataFrame:
    df = pd.DataFrame(linhas, columns=colunas)
    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])
    return df


_TIPO_DA_BASE: dict[str | None, TipoDaDecisao] = {
    "monocraticas": "monocratica", "vice_presidencia": "decisao_presidencia",
}
#: O começo do nome do documento das turmas, que segue com a sessão no sistema antigo ("Voto de Sessão").
_TIPO_DO_DOCUMENTO: dict[str, TipoDaDecisao] = {"Acórdão": "acordao", "Voto": "voto", "Ata": "ata", "Ementa": "ementa"}


def _tipo_da_decisao(base: str | None, documento: str | None) -> TipoDaDecisao | None:
    """O tipo pela base das monocráticas e da Vice-Presidência ou, nas turmas recursais, pelo documento."""
    return _TIPO_DA_BASE.get(base) or tipo_pelo_comeco(documento, _TIPO_DO_DOCUMENTO)


def decisoes_parse(paginas: list[str]) -> pd.DataFrame:
    """As decisões das ``paginas`` do ``cjsg``, sem o documento que o portal repete em outra página."""
    linhas = [
        {
            **linha,
            "id_acordao": linha["id"],
            "base": base,
            "instancia": ACERVOS[base].instancia if base else None,
            "tipo_decisao": _tipo_da_decisao(base, linha["tipo_documento"]),
        }
        for html in paginas
        for base in (base_da_pagina(html),)
        for linha in _linhas(html)
    ]
    return sem_documento_repetido(_tabela(linhas, _COLUNAS_CJSG))


def sentencas_parse(paginas: list[str]) -> pd.DataFrame:
    """As sentenças das ``paginas`` do ``cjpg``."""
    linhas = [
        {**linha, "id_sentenca": linha["id"]} for html in paginas for linha in _linhas(html)
    ]
    return _tabela(linhas, _COLUNAS_CJPG)


def sem_documento_repetido(df: pd.DataFrame) -> pd.DataFrame:
    """``df`` sem os documentos que o portal repete entre as páginas das turmas recursais.

    A mesma regra vale para as páginas em memória e para as tabelas da pasta
    de ``retomada``, gravadas uma página por vez. A tabela de acórdãos, sem a
    coluna ``base``, sai como veio.
    """
    return sem_repetidos(df, "id_acordao") if "base" in df else df
