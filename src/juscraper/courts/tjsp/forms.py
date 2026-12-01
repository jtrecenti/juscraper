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

from typing import TYPE_CHECKING, Any

from .._esaj.forms import campos_comuns_cjsg

if TYPE_CHECKING:
    from .._esaj.schemas import InputCJSGEsajBase


def build_tjsp_cjsg_body(inp: InputCJSGEsajBase) -> dict[str, Any]:
    """Build the POST body for TJSP ``cjsg/resultadoCompleta.do``.

    ``baixar_sg`` é de :class:`~juscraper.courts.tjsp.schemas.InputCJSGTJSP`;
    com outro schema da família, vale ``True``.
    """
    tipo_param = "A" if inp.tipo_decisao == "acordao" else "D"
    origem = "T" if getattr(inp, "baixar_sg", True) else "R"
    return {
        **campos_comuns_cjsg(inp),
        "dados.ordenacao": "dtPublicacao",
        "dados.origensSelecionadas": origem,
        "tipoDecisaoSelecionados": tipo_param,
    }
