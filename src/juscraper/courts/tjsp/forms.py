"""Form body builder for TJSP cjsg.

Constrói o payload que o TJSP de fato aceita em
``https://esaj.tjsp.jus.br/cjsg/resultadoCompleta.do``. Diverge do builder
eSAJ-puro (`juscraper.courts._esaj.forms.build_cjsg_form_body`) em três
pontos funcionais:

- Não envia ``conversationId``: o formulário do TJSP traz o input vazio, e a
  página de ``trocaDePagina.do`` não o devolve, então não há valor a repassar
  na paginação (conferido ao vivo em 16/11/2026).
- Não envia ``dados.dtPublicacaoInicio/Fim`` (o form do TJSP não tem o
  par de campos de publicação; só filtra por julgamento).
- Mapeia ``baixar_sg: bool`` em ``dados.origensSelecionadas``
  (``"T"`` quando ``True``, ``"R"`` quando ``False``) em vez de aceitar
  ``origem: Literal["T","R"]`` direto — a API pública do TJSP sempre
  expôs o toggle booleano.

O helper de teste ``tests/fixtures/capture/_util.py::make_tjsp_cjsg_body``
espelha a saída desta função para permitir que os contratos offline
verifiquem o payload via ``urlencoded_params_matcher``.
"""
from __future__ import annotations

from typing import Any

from .._esaj.forms import campos_comuns_cjsg


def build_tjsp_cjsg_body(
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
    baixar_sg: bool = True,
    tipo_decisao: str = "acordao",
) -> dict[str, Any]:
    """Build the POST body for TJSP ``cjsg/resultadoCompleta.do``."""
    tipo_param = "A" if tipo_decisao == "acordao" else "D"
    origem = "T" if baixar_sg else "R"
    return {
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
        "dados.ordenacao": "dtPublicacao",
        "dados.origensSelecionadas": origem,
        "tipoDecisaoSelecionados": tipo_param,
    }
