"""Form body builders for eSAJ cjsg POST.

Mirrors the exact payload sent by the 5 eSAJ-puros scrapers
(TJAC/TJAL/TJAM/TJCE/TJMS) before this refactor. TJSP has a slightly
different body (no ``conversationId``, no ``dtPublicacao*``, different
field order) and builds its own in ``TJSPScraper._build_cjsg_body``; the
fields both bodies share come from :func:`campos_comuns_cjsg`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .pessoas import COMARCAS_CJSG, JUIZES_PROLATORES_CJSG, RELATORES_CJSG

if TYPE_CHECKING:
    from .schemas import InputCJSGEsajBase, InputCJSGEsajPuro


_ORIGENS = {"segundo_grau": "T", "turma_recursal": "R"}


def origens_selecionadas(inp: InputCJSGEsajBase) -> list[str]:
    """As caixas de "Origem" marcadas, repetidas em ``dados.origensSelecionadas``, como o navegador as manda.

    O portal soma as duas: em 25 e 26/12/2026, "dano moral" deu 1.059 + 240 = 1.299 no TJSP,
    166 + 74 = 240 no TJMS, 23 + 16 = 39 no TJAC e 1.479 + 140 = 1.619 no TJAL.
    """
    return [_ORIGENS[instancia] for instancia in inp.instancias]


def campos_comuns_cjsg(inp: InputCJSGEsajBase) -> dict[str, str]:
    """Campos do POST de ``cjsg/resultadoCompleta.do`` iguais no eSAJ-puro e no TJSP.

    Devolve os campos na ordem em que os dois corpos os enviam; cada builder
    acrescenta antes e depois os campos que só ele manda.

    A comarca, o relator e o juiz prolator são campos de seleção múltipla
    (:mod:`~juscraper.courts._esaj.selecao`): cada item escolhido vai como
    ``<property>[<i>].<campo>``, e só esse campo filtra. Os eSAJ-puros não
    mostram a caixa de comarca, mas o servidor deles filtra pelo mesmo campo
    indexado (#1098).
    """
    return {
        "dados.buscaInteiroTeor": inp.pesquisa,
        "dados.pesquisarComSinonimos": "S",
        "dados.buscaEmenta": inp.ementa or "",
        "dados.nuProcOrigem": inp.numero_recurso or "",
        "dados.nuRegistro": "",
        **RELATORES_CJSG.campos_do_formulario(inp.relator),
        **JUIZES_PROLATORES_CJSG.campos_do_formulario(inp.juiz_prolator),
        "classesTreeSelection.values": inp.classe or "",
        "classesTreeSelection.text": "",
        "assuntosTreeSelection.values": inp.assunto or "",
        "assuntosTreeSelection.text": "",
        **COMARCAS_CJSG.campos_do_formulario(inp.comarca),
        "secoesTreeSelection.values": inp.orgao_julgador or "",
        "secoesTreeSelection.text": "",
        "dados.dtJulgamentoInicio": inp.data_julgamento_inicio or "",
        "dados.dtJulgamentoFim": inp.data_julgamento_fim or "",
        "dados.dtRegistroInicio": "",
        "dados.dtRegistroFim": "",
    }


def build_cjsg_form_body(inp: InputCJSGEsajPuro) -> dict[str, Any]:
    """Corpo do POST de ``cjsg/resultadoCompleta.do`` nos eSAJ-puros."""
    tipo_param = "A" if inp.tipo_decisao == "acordao" else "D"
    return {
        "conversationId": "",
        **campos_comuns_cjsg(inp),
        "dados.dtPublicacaoInicio": inp.data_publicacao_inicio or "",
        "dados.dtPublicacaoFim": inp.data_publicacao_fim or "",
        "dados.origensSelecionadas": origens_selecionadas(inp),
        "tipoDecisaoSelecionados": tipo_param,
        "dados.ordenacao": "dtPublicacao",
    }
