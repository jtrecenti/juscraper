"""Pydantic schemas for TJRR scraper endpoints.

Wired em :mod:`juscraper.courts.tjrr.client` via
:func:`juscraper.utils.params.apply_input_pipeline_search` (refs #93/#165).
A lista de campos bate byte-a-byte com a assinatura publica de
:meth:`TJRRScraper.cjsg` / :meth:`TJRRScraper.cjsg_download`.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import field_validator, model_validator

from ...schemas import (
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
)
from ...utils.cnj import clean_cnj

# Digitos com os separadores da mascara: o texto com letra nao vira busca so pelos digitos.
_NUMERO_COM_MASCARA = re.compile(r"[\d.\-\s]+")


class InputCJSGTJRR(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Accepted input for TJRR ``cjsg`` / ``cjsg_download``.

    Endpoint JSF/PrimeFaces com ViewState (jurisprudencia.tjrr.jus.br).
    Os kwargs que sobram caem aqui e sao rejeitados por ``extra="forbid"`` herdado de :class:`SearchBase`.
    O portal tem um intervalo de datas so, e o campo "Procedimento" diz se ele vale para a data
    de julgamento ou para a de publicacao: ``data_julgamento_*`` e ``data_publicacao_*`` nao vao juntos.
    """

    relator: Annotated[list | None, SemItemVazio] = None
    orgao_julgador: Annotated[list | None, SemItemVazio] = None
    classe: str | None = None
    numero_processo: str | None = None

    @field_validator("numero_processo")
    @classmethod
    def _numero_siscom_ou_projudi(cls, valor: str | None) -> str | None:
        # O campo do portal aceita o numero SISCOM (13 digitos) ou o PROJUDI/CNJ
        # (20), com ou sem mascara; o download manda so os digitos.
        if valor is not None and (not _NUMERO_COM_MASCARA.fullmatch(valor) or len(clean_cnj(valor)) not in (13, 20)):
            raise ValueError(
                f"numero_processo precisa do numero SISCOM (13 digitos) ou CNJ (20), com ou sem a mascara: {valor!r}."
            )
        return valor

    @model_validator(mode="after")
    def _um_intervalo_de_datas(self) -> InputCJSGTJRR:
        julgamento = self.data_julgamento_inicio or self.data_julgamento_fim
        publicacao = self.data_publicacao_inicio or self.data_publicacao_fim
        if julgamento and publicacao:
            raise ValueError(
                "O TJRR tem um intervalo de datas so: passe data_julgamento_* ou data_publicacao_*, nao os dois."
            )
        return self


class OutputCJSGTJRR(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJRRScraper.cjsg`.

    Reflete ``tjrr.parse.cjsg_parse_manager`` — parser HTML JSF/PrimeFaces.
    """

    classe: str | None = None
    tipo_decisao: Literal["acordao", "monocratica"] | None = None
