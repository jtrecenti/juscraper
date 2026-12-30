"""Schemas do ``cjsg`` do TJPE, na API do +Jurisprudência."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...schemas import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia, TipoDaDecisao, exigir_algum_criterio

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJPEScraper``.
TipoDecisao = Literal["acordaos", "monocraticas", "todos"]
MeioTramitacao = Literal["FISICO", "ELETRONICO"]

# Com mais caracteres na pesquisa livre, a API responde HTTP 500 ("Erro ao
# processar a consulta."): 100 passam e 101 não, também com acento (18/12/2026).
# O campo do formulário para em 100.
MAX_PESQUISA = 100


class InputCJSGTJPE(SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJPEScraper.cjsg`."""

    relator: str | None = Field(default=None, description=f"Nome inteiro, {PELO_NOME_DA_OPCAO}.")
    classe: str | None = Field(
        default=None,
        description='Código CNJ da classe, como na lista do formulário (``"198"`` é apelação cível).',
    )
    assunto: str | None = Field(default=None, description="Código CNJ do assunto, como na lista do formulário.")
    meio_tramitacao: MeioTramitacao | None = Field(default=None, description="Sem valor, busca os dois meios.")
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
    """Colunas de :meth:`TJPEScraper.cjsg`, uma por campo da API (``chave`` vira ``id_documento``)."""

    numero_antigo: str | None = None
    instancia: Instancia | None = None
    classe: str | None = None
    assunto: str | None = None
    data_hora_julgamento: datetime | None = None
    data_hora_publicacao: datetime | None = None
    acordao: str | None = None
    decisao: str | None = None
    meio_tramitacao: str | None = None
    tipo_decisao: TipoDaDecisao | None = None
    id_documento: str | None = None
