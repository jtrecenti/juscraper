"""Pydantic schemas for TJPE scraper endpoints.

Wired em :meth:`juscraper.courts.tjpe.client.TJPEScraper.cjsg_download`
desde o #197 — kwargs desconhecidos viram :class:`TypeError` em ambos
``cjsg`` e ``cjsg_download``. ``cjsg`` e wrapper trivial
(``download → parse``).
"""
from __future__ import annotations

from typing import Literal

from pydantic import field_validator, model_validator

from ...schemas import (
    AutoChunkMixin,
    DataJulgamentoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...utils.params import exigir_algum_criterio, informado

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJPEScraper``.
TipoDecisao = Literal["acordaos", "monocraticas", "todos"]


class InputCJSGTJPE(SearchBase, DataJulgamentoMixin, AutoChunkMixin, RetomadaMixin):
    """Accepted input for TJPE ``cjsg`` / ``cjsg_download``.

    Endpoint JSF/RichFaces com ViewState. Os kwargs que sobram caem aqui e
    sao rejeitados por ``extra="forbid"`` herdado de :class:`SearchBase`.
    Filtro de data de julgamento herdado de :class:`DataJulgamentoMixin`.
    ``auto_chunk`` (de :class:`AutoChunkMixin`) divide por data de julgamento
    a busca que chega ao teto de 1000 documentos, somados acórdãos e
    monocráticas.

    Sem ``pesquisa`` nem filtro, levanta ``ValidationError`` antes da
    requisição: o portal responde "Nenhum documento encontrado" à busca sem
    critério, e o resultado sairia vazio sem ser.
    """

    relator: str | None = None
    classe: str | None = None
    assunto: str | None = None
    meio_tramitacao: str | None = None
    tipo_decisao: TipoDecisao = "acordaos"

    @field_validator("meio_tramitacao", mode="before")
    @classmethod
    def _meio_em_branco_e_sem_meio(cls, valor: object) -> object:
        # Em branco iria ao portal como a opção "Ambos", que perde processos;
        # sem meio, o raspador busca os físicos e depois os eletrônicos.
        return valor if not isinstance(valor, str) or informado(valor) else None

    @model_validator(mode="after")
    def _exige_criterio(self) -> InputCJSGTJPE:
        # Sondagem de 01/12/2026, de dia, no raspador e no navegador: sem termo
        # nem filtro, ou só com ``meio_tramitacao``, "Nenhum documento
        # encontrado"; só com ``relator``, ``classe``, ``assunto`` ou as
        # datas, a lista de acórdãos. De madrugada, as buscas com data também
        # voltaram sem documento, com a pesquisa do portal fora do ar.
        exigir_algum_criterio(
            "TJPE cjsg",
            'Sem critério, o portal responde "Nenhum documento encontrado", e o resultado sairia vazio.',
            pesquisa=self.pesquisa,
            relator=self.relator,
            classe=self.classe,
            assunto=self.assunto,
            data_julgamento_inicio=self.data_julgamento_inicio,
            data_julgamento_fim=self.data_julgamento_fim,
        )
        return self


class OutputCJSGTJPE(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJPEScraper.cjsg`.

    Reflete ``tjpe.parse.cjsg_parse`` apos renomeacao canonica
    (``classe_cnj`` -> ``classe``, ``assunto_cnj`` -> ``assunto``).
    O texto do acórdão sai em ``acordao``; o da decisão monocrática (rótulo
    ``Decisão`` do portal, mesmo nome do ``cjsg`` do TJSC) sai em ``decisao``.
    """

    classe: str | None = None
    assunto: str | None = None
    acordao: str | None = None
    decisao: str | None = None
    meio_tramitacao: str | None = None
    url_inteiro_teor: str | None = None
