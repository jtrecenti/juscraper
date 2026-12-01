"""Form body builders for eSAJ cjsg POST.

Mirrors the exact payload sent by the 5 eSAJ-puros scrapers
(TJAC/TJAL/TJAM/TJCE/TJMS) before this refactor. TJSP has a slightly
different body (no ``conversationId``, no ``dtPublicacao*``, different
field order) and builds its own in ``juscraper.courts.tjsp.forms``; the
fields both bodies share come from :func:`campos_comuns_cjsg`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .schemas import InputCJSGEsajBase


def campos_comuns_cjsg(inp: InputCJSGEsajBase) -> dict[str, str]:
    """Campos do POST de ``cjsg/resultadoCompleta.do`` iguais no eSAJ-puro e no TJSP.

    Devolve os campos na ordem em que os dois corpos os enviam; cada builder
    acrescenta antes e depois os campos que só ele manda.
    """
    return {
        "dados.buscaInteiroTeor": inp.pesquisa,
        "dados.pesquisarComSinonimos": "S",
        "dados.buscaEmenta": inp.ementa or "",
        "dados.nuProcOrigem": inp.numero_recurso or "",
        "dados.nuRegistro": "",
        "agenteSelectedEntitiesList": "",
        "contadoragente": "0",
        "contadorMaioragente": "0",
        "codigoCr": "",
        "codigoTr": "",
        "nmAgente": "",
        "juizProlatorSelectedEntitiesList": "",
        "contadorjuizProlator": "0",
        "contadorMaiorjuizProlator": "0",
        "codigoJuizCr": "",
        "codigoJuizTr": "",
        "nmJuiz": "",
        "classesTreeSelection.values": inp.classe or "",
        "classesTreeSelection.text": "",
        "assuntosTreeSelection.values": inp.assunto or "",
        "assuntosTreeSelection.text": "",
        "comarcaSelectedEntitiesList": "",
        "contadorcomarca": "1",
        "contadorMaiorcomarca": "1",
        "cdComarca": inp.comarca or "",
        "nmComarca": "",
        "secoesTreeSelection.values": inp.orgao_julgador or "",
        "secoesTreeSelection.text": "",
        "dados.dtJulgamentoInicio": inp.data_julgamento_inicio or "",
        "dados.dtJulgamentoFim": inp.data_julgamento_fim or "",
        "dados.dtRegistroInicio": "",
        "dados.dtRegistroFim": "",
    }


def build_cjsg_form_body(inp: InputCJSGEsajBase) -> dict[str, Any]:
    """Return the form body expected by ``cjsg/resultadoCompleta.do`` (eSAJ-puros).

    ``origem`` e ``data_publicacao_*`` são de
    :class:`~juscraper.courts._esaj.schemas.InputCJSGEsajPuro`; com outro
    schema da família, saem ``"T"`` e vazios.
    """
    tipo_param = "A" if inp.tipo_decisao == "acordao" else "D"
    return {
        "conversationId": "",
        **campos_comuns_cjsg(inp),
        "dados.dtPublicacaoInicio": getattr(inp, "data_publicacao_inicio", None) or "",
        "dados.dtPublicacaoFim": getattr(inp, "data_publicacao_fim", None) or "",
        "dados.origensSelecionadas": getattr(inp, "origem", "T"),
        "tipoDecisaoSelecionados": tipo_param,
        "dados.ordenacao": "dtPublicacao",
    }
