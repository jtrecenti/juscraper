"""Leitura dos vínculos de um processo nas páginas do ``cpopg`` do eSAJ, para o ``vinculos`` da família.

A página do processo aponta outros processos em seis lugares: os links "Processo principal" e "Apensado ao" do
cabeçalho, a seção dos incidentes, recursos e execuções de sentença, a dos apensos, a distribuição por
dependência e o campo "Outros números". As duas seções dizem por escrito quando não há nada nelas ("Não há
incidentes...").
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple, TypeVar

import pandas as pd

from ...common.cnj import CNJ_FORMATADO_RE
from ...core.failures import MOTIVO_RESPOSTA_INESPERADA
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...utils.vinculos import linha_sem_informacao, linhas_do_processo, tabela_de_vinculos
from .cpopg_parse import codigo_do_link, dados_da_pagina, incidentes_da_pagina, ler_arquivos, registros_da_tabela
from .falhas_processo import cnj_da_pasta, numero_da_chave
from .parse import DATA_AUSENTE
from .secoes import linhas_da_tabela, tabela_da_secao

logger = logging.getLogger("juscraper.esaj.vinculos")

_INCIDENTES = "Incidentes, ações incidentais, recursos e execuções de sentenças"
_APENSOS = "Apensos, Entranhados e Unificados"
_COLUNAS_DOS_APENSOS = ("file_path", "numero", "classe", "apensamento", "motivo")

RESULTADO_DA_BUSCA = "Resultado da busca pelo número"
"""A ``relacao`` do processo que a busca do número lista, nos dois graus."""

_Vinculos = list[dict[str, Any]]
_T = TypeVar("_T")


def vinculos_do_processo(
    arquivos: list[Path],
    sem_arquivo: dict[str, str],
    tribunal: str,
    fonte: str = "cpopg",
    linhas_das_paginas: Callable[[list[Path], dict[str, Any]], list[dict[str, Any]]] | None = None,
) -> pd.DataFrame:
    """A tabela de vínculos de um processo, das páginas dele ou de ``{CNJ: motivo}`` do que não foi baixado.

    A página que o parser recusa vira uma linha ``nao_informado`` com ``resposta_inesperada``, ao lado do que as
    outras páginas do mesmo número trouxeram. ``linhas_das_paginas`` lê as páginas de outra ``fonte`` (o ``cposg``
    do TJSP), com as colunas da consulta; sem ele, a leitura é a do ``cpopg``.
    """
    consulta = {"tribunal": tribunal, "fonte": fonte}
    linhas = [
        linha_sem_informacao({"id_cnj": numero_da_chave(chave), **consulta}, motivo)
        for chave, motivo in sem_arquivo.items()
    ]
    if arquivos:
        ler = linhas_das_paginas or _linhas_das_paginas
        linhas += ler(arquivos, {"id_cnj": cnj_da_pasta(arquivos[0]), **consulta})
    return tabela_de_vinculos(linhas, DATA_AUSENTE)


def ler_paginas(arquivos: list[Path], ler: Callable[[Path], _T]) -> tuple[list[_T], bool]:
    """O que ``ler`` tira de cada página e se alguma foi recusada, o que sai também no log."""
    paginas, recusadas = ler_arquivos(arquivos, ler)
    for arquivo, erro in recusadas:
        logger.warning("Página %s não lida: %s", arquivo.name, erro)
    return paginas, bool(recusadas)


def _linhas_das_paginas(arquivos: list[Path], consulta: dict[str, Any]) -> list[dict[str, Any]]:
    """As linhas das páginas que a busca de um número trouxe: a do processo e as que a busca lista com ele."""
    paginas, recusadas = ler_paginas(arquivos, partial(_ler_pagina, id_cnj=consulta["id_cnj"]))
    falhas = []
    # Se a busca só listou processos de outro CNJ, não se sabe o que a página do número pedido diz.
    if recusadas or all(pagina.de_outro for pagina in paginas):
        falhas = [linha_sem_informacao(consulta, MOTIVO_RESPOSTA_INESPERADA if recusadas else None)]
    # Os da busca por último: o processo que a página também aponta fica com o que ela diz dele.
    vinculos = [v for pagina in sorted(paginas, key=lambda pagina: pagina.de_outro) for v in pagina.vinculos]
    if falhas and not vinculos:
        return falhas
    nao_ha = all(pagina.declara_que_nao_ha for pagina in paginas)
    return linhas_do_processo(consulta, vinculos, sem_vinculo=nao_ha) + falhas


class _Pagina(NamedTuple):
    """O que uma página diz: os vínculos, se declara que não há e se é a de outro processo que a busca listou."""

    vinculos: _Vinculos
    declara_que_nao_ha: bool
    de_outro: bool = False


def _ler_pagina(arquivo: Path, id_cnj: str | None) -> _Pagina:
    doc = parse_html(arquivo.read_text(encoding="utf-8"))
    dados = dados_da_pagina(doc, str(arquivo))
    outro = _outro_processo(doc, dados, arquivo, id_cnj)
    if outro is not None:
        return _Pagina([outro], declara_que_nao_ha=False, de_outro=True)
    # A página do incidente numerado, de mesmo CNJ, aponta o próprio processo pedido.
    links = css_select(doc, "a.processoPrinc, a.processoPaiApenso")
    pedido = {codigo_do_link(link) for link in links if cnj_do_texto(element_text(link)) == id_cnj} - {None}
    vinculos = [v for v in _vinculos_da_pagina(doc, dados, id_cnj) if v.get("id_vinculado") not in pedido]
    return _Pagina(vinculos, declara_que_nao_ha=not vinculos and _declara_que_nao_ha(doc))


def _outro_processo(
    doc: HtmlElement, dados: dict[str, Any], arquivo: Path, id_cnj: str | None
) -> dict[str, Any] | None:
    """O vínculo com o processo de outro CNJ que a busca do número listou; ``None`` na página do próprio número."""
    numero = outro_cnj(dados["processo"], id_cnj)
    if numero is None:
        return None
    principais = {cnj_do_texto(element_text(link)) for link in css_select(doc, "a.processoPrinc")}
    return {
        "sentido": "derivado" if id_cnj in principais else "relacionado",
        "processo_vinculado": numero,
        # O nome do arquivo é ``<cnj limpo>_<processo.codigo>.html``.
        "id_vinculado": arquivo.stem.partition("_")[2] or None,
        "classe": dados["classe"],
        "relacao": RESULTADO_DA_BUSCA,
    }


def _vinculos_da_pagina(doc: HtmlElement, dados: dict[str, Any], id_cnj: str | None) -> _Vinculos:
    """O que a página do processo aponta, do lugar que diz o sentido do vínculo para o que não diz."""
    return [
        *_do_cabecalho(doc, "a.processoPrinc", "principal", "Processo principal", id_cnj),
        *_do_cabecalho(doc, "a.processoPaiApenso", "relacionado", "Apensado ao", id_cnj),
        *(
            {
                "sentido": "derivado",
                "processo_vinculado": outro_cnj(incidente["id_incidente"], id_cnj),
                "id_vinculado": incidente["cd_incidente"],
                "classe": incidente["classe"],
                "relacao": _INCIDENTES,
                "data": incidente["data"],
            }
            for incidente in incidentes_da_pagina(doc, dados["file_path"])
        ),
        *_apensos(doc, dados["file_path"], id_cnj),
        *_relacionados_do_cabecalho(dados, id_cnj),
    ]


def _do_cabecalho(doc: HtmlElement, seletor: str, sentido: str, relacao: str, id_cnj: str | None) -> _Vinculos:
    """O processo do link do cabeçalho, menos na página do incidente numerado, que tem o mesmo CNJ dele."""
    vinculos = []
    for link in css_select(doc, seletor):
        numero = outro_cnj(element_text(link), id_cnj)
        if numero is not None:
            vinculos.append({
                "sentido": sentido,
                "processo_vinculado": numero,
                "id_vinculado": codigo_do_link(link),
                "relacao": relacao,
            })
    return vinculos


def _apensos(doc: HtmlElement, path: str, id_cnj: str | None) -> _Vinculos:
    """Os processos da seção dos apensos; o incidente numerado ("<CNJ> (01)") sai só com o código."""
    apensos = registros_da_tabela(tabela_da_secao(doc, "Apensos"), path, "apensos", _COLUNAS_DOS_APENSOS)
    return [
        {
            "sentido": "relacionado",
            "processo_vinculado": outro_cnj(apenso.get("numero"), id_cnj),
            "id_vinculado": codigo_do_link(css_first(linha, "a.processoApensado")),
            "classe": apenso.get("classe") or None,
            "relacao": _APENSOS,
            "data": apenso.get("apensamento"),
        }
        for apenso, linha in apensos
    ]


def _relacionados_do_cabecalho(dados: dict[str, Any], id_cnj: str | None) -> _Vinculos:
    """O CNJ da distribuição ("Dependência (<CNJ>)") e os de "Outros números", que não dizem qual é o principal."""
    distribuicao = dados["tipo_distribuicao"] or ""
    citados = [
        *((numero, distribuicao.partition("(")[0].strip()) for numero in CNJ_FORMATADO_RE.findall(distribuicao)),
        *((numero, "Outros números") for numero in CNJ_FORMATADO_RE.findall(dados.get("outros_numeros") or "")),
    ]
    return [
        {"sentido": "relacionado", "processo_vinculado": numero, "relacao": relacao}
        for numero, relacao in citados
        if numero != id_cnj
    ]


def cnj_do_texto(texto: str | None) -> str | None:
    """O primeiro CNJ formatado de ``texto``, ou ``None``."""
    numero = CNJ_FORMATADO_RE.search(texto or "")
    return numero.group(0) if numero is not None else None


def outro_cnj(texto: str | None, id_cnj: str | None) -> str | None:
    """O CNJ de ``texto``, ou ``None`` sem ele e quando é o do próprio processo."""
    numero = cnj_do_texto(texto)
    return numero if numero != id_cnj else None


def _declara_que_nao_ha(doc: HtmlElement) -> bool:
    """Se a página diz que não há incidentes, recursos nem execuções e, na seção dos apensos, se ela veio, o mesmo.

    A seção que falta não conta como declaração.
    """
    apensos = tabela_da_secao(doc, "Apensos")
    return diz_que_nao_ha(tabela_da_secao(doc, "Incidentes")) and (apensos is None or diz_que_nao_ha(apensos))


def diz_que_nao_ha(tabela: HtmlElement | None) -> bool:
    """Se a tabela da seção traz a frase "Não há ..." no lugar das linhas; a seção que falta não diz nada."""
    if tabela is None:
        return False
    return any(celulas[0].startswith("Não há") for celulas, _ in linhas_da_tabela(tabela) if len(celulas) == 1)
