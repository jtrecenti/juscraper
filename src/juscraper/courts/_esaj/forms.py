"""Form body builders for eSAJ cjsg POST.

Mirrors the exact payload sent by the 5 eSAJ-puros scrapers
(TJAC/TJAL/TJAM/TJCE/TJMS) before this refactor. TJSP has a slightly
different body (no ``conversationId``, no ``dtPublicacao*``, different
field order) and builds its own in ``juscraper.courts.tjsp.forms``; the
fields both bodies share come from :func:`campos_comuns_cjsg`.
"""
from __future__ import annotations

from typing import Any


def campos_comuns_cjsg(
    *,
    pesquisa: str,
    ementa: str | None,
    numero_recurso: str | None,
    classe: str | None,
    assunto: str | None,
    comarca: str | None,
    orgao_julgador: str | None,
    data_julgamento_inicio: str | None,
    data_julgamento_fim: str | None,
) -> dict[str, str]:
    """Campos do POST de ``cjsg/resultadoCompleta.do`` iguais no eSAJ-puro e no TJSP.

    Devolve os campos na ordem em que os dois corpos os enviam; cada builder
    acrescenta antes e depois os campos que só ele manda.
    """
    return {
        "dados.buscaInteiroTeor": pesquisa,
        "dados.pesquisarComSinonimos": "S",
        "dados.buscaEmenta": ementa or "",
        "dados.nuProcOrigem": numero_recurso or "",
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
        "classesTreeSelection.values": classe or "",
        "classesTreeSelection.text": "",
        "assuntosTreeSelection.values": assunto or "",
        "assuntosTreeSelection.text": "",
        "comarcaSelectedEntitiesList": "",
        "contadorcomarca": "1",
        "contadorMaiorcomarca": "1",
        "cdComarca": comarca or "",
        "nmComarca": "",
        "secoesTreeSelection.values": orgao_julgador or "",
        "secoesTreeSelection.text": "",
        "dados.dtJulgamentoInicio": data_julgamento_inicio or "",
        "dados.dtJulgamentoFim": data_julgamento_fim or "",
        "dados.dtRegistroInicio": "",
        "dados.dtRegistroFim": "",
    }


def build_cjsg_form_body(
    *,
    pesquisa: str,
    ementa: str | None = None,
    numero_recurso: str | None = None,
    classe: str | None = None,
    assunto: str | None = None,
    comarca: str | None = None,
    orgao_julgador: str | None = None,
    data_julgamento_inicio: str | None = None,
    data_julgamento_fim: str | None = None,
    data_publicacao_inicio: str | None = None,
    data_publicacao_fim: str | None = None,
    origem: str = "T",
    tipo_decisao: str = "acordao",
) -> dict[str, Any]:
    """Return the form body expected by ``cjsg/resultadoCompleta.do`` (eSAJ-puros)."""
    tipo_param = "A" if tipo_decisao == "acordao" else "D"
    return {
        "conversationId": "",
        **campos_comuns_cjsg(
            pesquisa=pesquisa,
            ementa=ementa,
            numero_recurso=numero_recurso,
            classe=classe,
            assunto=assunto,
            comarca=comarca,
            orgao_julgador=orgao_julgador,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
        ),
        "dados.dtPublicacaoInicio": data_publicacao_inicio or "",
        "dados.dtPublicacaoFim": data_publicacao_fim or "",
        "dados.origensSelecionadas": origem,
        "tipoDecisaoSelecionados": tipo_param,
        "dados.ordenacao": "dtPublicacao",
    }
