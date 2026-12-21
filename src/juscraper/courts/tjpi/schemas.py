"""Schemas do ``cjsg`` do TJPI."""
from __future__ import annotations

import unicodedata
from typing import ClassVar, Literal

from pydantic import Field, field_validator, model_validator

from ...schemas import OutputCJSGBase, SearchBase
from ...schemas.mixins import DataJulgamentoMixin, RetomadaMixin
from ...utils.params import exigir_algum_criterio

TipoTJPI = Literal["", "Acórdão", "Decisão Terminativa", "Súmula", "Tese de Turma de Uniformização"]
"""Opções do filtro ``tipo`` no formulário do portal; vazio (ou ``None``) busca todos os tipos."""


class InputCJSGTJPI(SearchBase, DataJulgamentoMixin, RetomadaMixin):
    """Filtros do ``cjsg`` do TJPI.

    Sem ``pesquisa``, levanta ``ValidationError``: o portal não busca sem
    termo, nem só com os filtros. Não há filtro de data de publicação.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    # O portal compara o valor exato: sem acento, devolve 0 resultados sem
    # erro (17/12/2026). Por isso o ``Literal`` recusa os valores sem acento.
    tipo: TipoTJPI | None = Field(
        default=None, description="Valor do formulário, com acento; vazio ou ``None`` busca todos."
    )
    relator: str | None = Field(default=None, description="Nome exato, como na lista do formulário.")
    classe: str | None = Field(default=None, description="Nome exato, como na lista do formulário.")
    orgao: str | None = Field(default=None, description="Órgão julgador, com o nome exato da lista do formulário.")

    @field_validator("tipo", mode="before")
    @classmethod
    def _tipo_do_formulario(cls, valor: object) -> object:
        return unicodedata.normalize("NFC", valor) if isinstance(valor, str) else valor

    @model_validator(mode="after")
    def _exige_termo(self) -> InputCJSGTJPI:
        # Sondagem de 01/12/2026: ``q`` vazio devolve HTTP 200 com só a moldura
        # da página (4,5 KB), sem resultados nem o aviso de busca vazia, também
        # com data, tipo, classe ou órgão, que com um termo filtram normalmente.
        exigir_algum_criterio(
            "TJPI cjsg",
            "Sem termo de busca, o portal devolve só a moldura da página, sem resultados nem aviso, "
            "mesmo com os filtros.",
            pesquisa=self.pesquisa,
        )
        return self


class OutputCJSGTJPI(OutputCJSGBase):
    """Colunas de :meth:`TJPIScraper.cjsg`, com ``data_publicacao`` e sem ``data_julgamento``."""

    tipo: str | None = None
    data_publicacao: str | None = None
    resumo: str | None = None
    inteiro_teor: str | None = None
    classe: str | None = None
    assunto: str | None = None
