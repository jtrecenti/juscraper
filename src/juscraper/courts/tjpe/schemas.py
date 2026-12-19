"""Pydantic schemas for TJPE scraper endpoints.

Wired em :meth:`juscraper.courts.tjpe.client.TJPEScraper.cjsg_download`
desde o #197 — kwargs desconhecidos viram :class:`TypeError` em ambos
``cjsg`` e ``cjsg_download``. ``cjsg`` e wrapper trivial
(``download → parse``) sobre a API do +Jurisprudência.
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
from ...utils.params import exigir_algum_criterio

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJPEScraper``.
TipoDecisao = Literal["acordaos", "monocraticas", "todos"]
MeioTramitacao = Literal["FISICO", "ELETRONICO"]

# Com mais caracteres na pesquisa livre, a API responde HTTP 500 ("Erro ao
# processar a consulta."): 100 passam e 101 não, também com acento (18/12/2026).
# O campo do formulário para em 100.
MAX_PESQUISA = 100


class InputCJSGTJPE(SearchBase, DataJulgamentoMixin, AutoChunkMixin, RetomadaMixin):
    """Accepted input for TJPE ``cjsg`` / ``cjsg_download``.

    API JSON do +Jurisprudência. Os kwargs que sobram caem aqui e
    sao rejeitados por ``extra="forbid"`` herdado de :class:`SearchBase`.
    Filtro de data de julgamento herdado de :class:`DataJulgamentoMixin`.
    ``auto_chunk`` (de :class:`AutoChunkMixin`) divide por data de julgamento
    a busca que chega ao teto de 10.000 decisões.

    Sem ``pesquisa`` nem filtro, levanta ``ValidationError`` antes da
    requisição: a busca sem critério traz o acervo inteiro (a contagem para no
    teto de 10.000), e a divisão por data baixaria tudo. A ``pesquisa`` com
    mais de :data:`MAX_PESQUISA` caracteres também levanta.
    """

    relator: str | None = None
    classe: str | None = None
    assunto: str | None = None
    meio_tramitacao: MeioTramitacao | None = None
    tipo_decisao: TipoDecisao = "acordaos"

    @field_validator("pesquisa")
    @classmethod
    def _pesquisa_cabe_no_campo(cls, valor: str) -> str:
        # Os espaços das pontas não vão à API.
        valor = valor.strip()
        if len(valor) > MAX_PESQUISA:
            raise ValueError(
                f"a pesquisa do TJPE aceita até {MAX_PESQUISA} caracteres (recebeu {len(valor)}); "
                "com mais, o portal responde HTTP 500."
            )
        return valor

    @field_validator("relator", "classe", "assunto", "meio_tramitacao", mode="before")
    @classmethod
    def _em_branco_e_sem_filtro(cls, valor: object) -> object:
        # Em branco é o mesmo que sem o filtro (no meio, a busca nos dois meios).
        return valor.strip() or None if isinstance(valor, str) else valor

    @model_validator(mode="after")
    def _exige_criterio(self) -> InputCJSGTJPE:
        # Sem termo nem filtro, ou só com ``meio_tramitacao`` ou
        # ``tipo_decisao``, a API conta 10.000, o teto (18/12/2026).
        exigir_algum_criterio(
            "TJPE cjsg",
            "Sem critério, a busca traz o acervo inteiro, e a divisão por data baixaria tudo.",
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

    Reflete ``tjpe.parse.cjsg_parse``: cada campo da API do +Jurisprudência
    numa coluna (``textoEmenta`` em ``ementa``, ``textoAcordao`` em
    ``acordao``, ``textoDecisao`` em ``decisao``, ``origem`` em
    ``meio_tramitacao``, ``tipoSentenca`` em ``tipo_decisao`` e ``chave`` em
    ``id_documento``).
    """

    numero_antigo: str | None = None
    classe: str | None = None
    assunto: str | None = None
    acordao: str | None = None
    decisao: str | None = None
    meio_tramitacao: str | None = None
    tipo_decisao: str | None = None
    id_documento: str | None = None
