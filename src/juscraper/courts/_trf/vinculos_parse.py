"""Leitura dos vínculos na consulta pública do PJe (TRF5 e TJPE), para o ``vinculos`` da família.

O campo "Processo referência" liga os dois: o detalhe do derivado o mostra com o número do principal, e a busca por
ele lista os derivados. O campo que falta não quer dizer que não há vínculo: em 25/12/2026, três de quatro embargos
à execução fiscal do TRF5 não o traziam.
"""
from __future__ import annotations

import re
from typing import Any

from ...common.cnj import CNJ_FORMATADO_RE, cnj_formatado
from ...core.exceptions import PaginaInesperadaError
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...utils.vinculos import VinculosLidos
from .parse import _norm_ws, pares_do_detalhe

LIMITE_DA_BUSCA = 30
"""Quantos processos a busca mostra, no máximo, sem paginador.

Em 25/12/2026, a do TJPE e a do TRF5 diziam "somente os 30 primeiros serão exibidos" e contavam "30 resultados
encontrados", sem o total.
"""

_REFERENCIA = "Processo referência"
_ID_DA_LINHA_RE = re.compile(r"fPP:processosTable:(\d+):")
_CONTAGEM_RE = re.compile(r"(\d+) resultados encontrados")


def principal_do_detalhe(detail_html: str, id_cnj: str) -> list[dict[str, Any]]:
    """O vínculo com o processo de "Processo referência", ou lista vazia sem ele ou com o próprio número."""
    return [
        {"sentido": "principal", "processo_vinculado": cnj_formatado(numero), "relacao": _REFERENCIA}
        for rotulo, numero in pares_do_detalhe(parse_html(detail_html))
        if rotulo == _REFERENCIA and numero and cnj_formatado(numero) != id_cnj
    ]


def derivados_da_busca(search_html: str, id_cnj: str, tribunal: str) -> VinculosLidos:
    """Os processos que a busca por "Processo referência" lista, já conferida como a página da busca.

    Saem ``incompletos`` quando a contagem da página chega a :data:`LIMITE_DA_BUSCA` ou passa das linhas: no TRF5,
    em 25/12/2026, uma busca contava 18 processos e mostrava um.

    Raises:
        PaginaInesperadaError: Linha sem o número do processo, ou linhas sem a contagem.
    """
    tabela = css_first(parse_html(search_html), "table[id='fPP:processosTable']")
    linhas = [] if tabela is None else css_select(tabela, "tr.rich-table-row")
    contagem = None if tabela is None else _CONTAGEM_RE.search(element_text(tabela, " "))
    derivados = [_derivado(linha) for linha in linhas]
    if (linhas and contagem is None) or not all(derivado["processo_vinculado"] for derivado in derivados):
        raise PaginaInesperadaError(
            f"{tribunal}: a busca por processo referência traz linha sem número ou não traz a contagem dos processos.",
            tribunal=tribunal,
            etapa="busca",
        )
    total = int(contagem.group(1)) if contagem else 0
    return VinculosLidos(
        [derivado for derivado in derivados if derivado["processo_vinculado"] != id_cnj],
        incompletos=total >= LIMITE_DA_BUSCA or total != len(linhas),
    )


def _derivado(linha: HtmlElement) -> dict[str, Any]:
    """Uma linha da busca: ``CLASSE <a><b>Sigla <CNJ> - assunto</b></a> partes`` na segunda célula."""
    celula = css_first(linha, "td + td")
    link = css_first(linha, "td + td b")
    numero = CNJ_FORMATADO_RE.search("" if link is None else element_text(link))
    codigo = _ID_DA_LINHA_RE.match("" if celula is None else celula.get("id") or "")
    return {
        "sentido": "derivado",
        "processo_vinculado": numero.group(0) if numero else None,
        "id_vinculado": codigo.group(1) if codigo else None,
        "classe": None if celula is None else _norm_ws(celula.text) or None,
        "relacao": _REFERENCIA,
    }
