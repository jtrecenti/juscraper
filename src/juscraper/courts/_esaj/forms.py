"""Form body builders for eSAJ cjsg POST.

Mirrors the exact payload sent by the 5 eSAJ-puros scrapers
(TJAC/TJAL/TJAM/TJCE/TJMS) before this refactor. TJSP has a slightly
different body (no ``conversationId``, no ``dtPublicacao*``, different
field order) and builds its own in ``juscraper.courts.tjsp.forms``; the
fields both bodies share come from :func:`campos_comuns_cjsg`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .pessoas import JUIZES_PROLATORES_CJSG, RELATORES_CJSG

if TYPE_CHECKING:
    from .schemas import InputCJSGEsajBase, InputCJSGEsajPuro


def campos_comuns_cjsg(inp: InputCJSGEsajBase) -> dict[str, str]:
    """Campos do POST de ``cjsg/resultadoCompleta.do`` iguais no eSAJ-puro e no TJSP.

    Devolve os campos na ordem em que os dois corpos os enviam; cada builder
    acrescenta antes e depois os campos que só ele manda.

    A comarca é de seleção múltipla no formulário do TJSP
    (``property="dados.comarcas"``): cada item escolhido vai como
    ``dados.comarcas[<i>].cdComarca``, e só esse campo filtra. ``cdComarca`` é
    a caixa de digitação, que o servidor ignora, e vai vazia, como no
    navegador depois da seleção. Os eSAJ-puros não mostram a caixa de comarca,
    mas o servidor deles filtra pelo mesmo campo indexado (#1098).

    O relator (``dados.agentes``) e o juiz prolator
    (``dados.juizesProlatores``) seguem o mesmo mecanismo, um item indexado por
    pessoa; as caixas ``codigoCr``/``codigoTr``/``nmAgente`` e
    ``codigoJuizCr``/``codigoJuizTr``/``nmJuiz`` vão vazias
    (:mod:`~juscraper.courts._esaj.pessoas`).
    """
    comarca = {"dados.comarcas[0].cdComarca": inp.comarca} if inp.comarca else {}
    return {
        "dados.buscaInteiroTeor": inp.pesquisa,
        "dados.pesquisarComSinonimos": "S",
        "dados.buscaEmenta": inp.ementa or "",
        "dados.nuProcOrigem": inp.numero_recurso or "",
        "dados.nuRegistro": "",
        "agenteSelectedEntitiesList": "",
        "contadoragente": RELATORES_CJSG.contador(inp.relator),
        "contadorMaioragente": RELATORES_CJSG.contador(inp.relator),
        "codigoCr": "",
        "codigoTr": "",
        "nmAgente": "",
        **RELATORES_CJSG.campos_indexados(inp.relator),
        "juizProlatorSelectedEntitiesList": "",
        "contadorjuizProlator": JUIZES_PROLATORES_CJSG.contador(inp.juiz_prolator),
        "contadorMaiorjuizProlator": JUIZES_PROLATORES_CJSG.contador(inp.juiz_prolator),
        "codigoJuizCr": "",
        "codigoJuizTr": "",
        "nmJuiz": "",
        **JUIZES_PROLATORES_CJSG.campos_indexados(inp.juiz_prolator),
        "classesTreeSelection.values": inp.classe or "",
        "classesTreeSelection.text": "",
        "assuntosTreeSelection.values": inp.assunto or "",
        "assuntosTreeSelection.text": "",
        "comarcaSelectedEntitiesList": "",
        "contadorcomarca": "1",
        "contadorMaiorcomarca": "1",
        "cdComarca": "",
        "nmComarca": "",
        **comarca,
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
        "dados.origensSelecionadas": inp.origem,
        "tipoDecisaoSelecionados": tipo_param,
        "dados.ordenacao": "dtPublicacao",
    }
