"""Parser do detalhe da consulta pública do PJe 1.x (seções judiciárias da 5ª Região).

Devolve as mesmas colunas do detalhe do PJe 2.x (:data:`~juscraper.courts._trf.parse.COLUNAS_DETALHE`). O 1.x não
mostra a jurisdição, o endereço do órgão nem os outros interessados, e as peças aparecem só nas movimentações.
"""
from __future__ import annotations

import re
from typing import Any

from ...core.html import HtmlElement, css_first, element_text, parse_html
from .._trf.parse import COLUNAS_DETALHE, MOV_RE, data_e_hora, elemento_por_sufixo, norm_ws, pares_do_detalhe

#: Começo do id da tabela do polo ativo, que só o detalhe do PJe 1.x tem.
MARCADOR = "namegridPartesPoloAtivo"

#: O último evento do processo que passou para o PJe 2.x: a cópia do 1.x parou nele.
EVENTO_DA_MIGRACAO = "Migrada a tramitação do processo"

_ROTULOS = {
    "Número": "processo",
    "Data de Distribuição": "data_distribuicao",
    "Classe Judicial": "classe",
    "Assunto": "assunto",
    "Órgão Julgador": "orgao_julgador",
}
_OAB_NO_FIM_RE = re.compile(r" - ([A-Z]{2}\s?\d+(?:-?[A-Z])?)$")
_ID_DO_DOCUMENTO_RE = re.compile(r"idProcessoDocumento=(\w+)")


def _linhas(doc: HtmlElement, tabela: str) -> list[list[HtmlElement]]:
    """As células de cada linha da tabela de id ``tabela``."""
    tbody = elemento_por_sufixo(doc, "tbody", f"{tabela}:tb")
    return [] if tbody is None else [tr.findall("td") for tr in tbody.findall("tr")]


def _polo(doc: HtmlElement, tabela: str) -> list[dict[str, str | None]]:
    """As partes no formato do PJe 2.x, ``Nome - OAB PB00000 (ADVOGADO)``.

    A terceira célula é a situação do CPF ou CNPJ na Receita, e não a da parte no processo: ``situacao`` sai vazia.
    """
    partes: list[dict[str, str | None]] = []
    for celulas in _linhas(doc, tabela):
        nome, tipo = (norm_ws(element_text(celula, " ")) for celula in celulas[:2])
        if nome:
            nome = _OAB_NO_FIM_RE.sub(r" - OAB \1", nome)
            partes.append({"participante": f"{nome} ({tipo})" if tipo else nome, "situacao": None})
    return partes


def _sem_dupla_codificacao(texto: str | None) -> str | None:
    """Desfaz o ``tramitaÃ§Ã£o`` do evento da migração, que o portal guarda em UTF-8 lido como latin-1."""
    try:
        return texto and texto.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return texto


def _data_e_descricao(texto: str | None) -> dict[str, Any]:
    """``data``, ``data_hora`` e ``descricao`` de ``dd/mm/aaaa hh:mm:ss - descrição``."""
    achado = MOV_RE.match(texto or "")
    if achado is None:
        return {**data_e_hora(None), "descricao": texto}
    return {**data_e_hora(achado.group(1)), "descricao": achado.group(2)}


def parse_detail(html: str) -> dict[str, Any]:
    """Lê o detalhe do PJe 1.x como um registro com as colunas de ``COLUNAS_DETALHE``."""
    doc = parse_html(html)
    registro: dict[str, Any] = dict.fromkeys(COLUNAS_DETALHE)
    for rotulo, valor in pares_do_detalhe(doc):
        if rotulo in _ROTULOS:
            registro[_ROTULOS[rotulo]] = valor
    if registro["assunto"]:
        registro["assunto"] = " - ".join(filter(None, (p.strip() for p in registro["assunto"].split("|"))))
    movimentacoes: list[dict[str, Any]] = []
    documentos: list[dict[str, Any]] = []
    for _icone, movimento, documento, *_ in _linhas(doc, "processoEvento"):
        texto = norm_ws(element_text(documento, " "))
        evento = _sem_dupla_codificacao(norm_ws(element_text(movimento, " ")))
        movimentacoes.append({**_data_e_descricao(evento), "documento": texto})
        link = css_first(documento, "a[onclick]")
        achado = _ID_DO_DOCUMENTO_RE.search(link.get("onclick") or "") if link is not None else None
        if achado:
            documentos.append({"id": achado.group(1), **_data_e_descricao(texto)})
    return registro | {
        "polo_ativo": _polo(doc, f"{MARCADOR}List"),
        "polo_passivo": _polo(doc, "namegridPartesPoloPassivoList"),
        "outros_interessados": [],
        "movimentacoes": movimentacoes,
        "documentos": documentos,
    }
