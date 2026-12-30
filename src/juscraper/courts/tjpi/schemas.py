"""Schemas do ``cjsg`` e do ``baixar_acordaos`` do TJPI."""
from __future__ import annotations

import unicodedata
from typing import ClassVar, Literal

from pydantic import Field, field_validator, model_validator

from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...schemas import OutputCJSGBase, SearchBase
from ...schemas.cjsg import Instancia, TipoDaDecisao, exigir_algum_criterio
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase
from ...schemas.mixins import CountOnlyMixin, DataPublicacaoMixin, OutputDataPublicacaoMixin, RetomadaMixin

TipoTJPI = Literal["", "Acórdão", "Decisão Terminativa", "Súmula", "Tese de Turma de Uniformização"]
"""Opções do filtro ``tipo`` no formulário do portal; vazio (ou ``None``) busca todos os tipos."""


class InputCJSGTJPI(SearchBase, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJPIScraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    # O portal compara o valor exato: sem acento, devolve 0 resultados sem
    # erro (17/12/2026). Por isso o ``Literal`` recusa os valores sem acento.
    tipo: TipoTJPI | None = Field(
        default=None, description="Valor do formulário, com acento; vazio ou ``None`` busca todos."
    )
    relator: str | None = Field(default=None, description=f"Nome, {PELO_NOME_DA_OPCAO} do formulário.")
    classe: str | None = Field(default=None, description=f"Nome, {PELO_NOME_DA_OPCAO} do formulário.")
    orgao: str | None = Field(default=None, description=f"Órgão julgador, {PELO_NOME_DA_OPCAO} do formulário.")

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


class OutputCJSGTJPI(OutputCJSGBase, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJPIScraper.cjsg`, com ``data_publicacao`` e sem ``data_julgamento``."""

    tipo: str | None = None
    resumo: str | None = None
    inteiro_teor: str | None = None
    id_documento: str | None = None
    classe: str | None = None
    assunto: str | None = None
    relator: str | None = None
    orgao_julgador: str | None = None
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None


class InputBaixarAcordaosTJPI(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJPIScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJPI(OutputBaixarAcordaosBase, OutputCJSGTJPI):
    """Colunas de :meth:`TJPIScraper.baixar_acordaos`: as do :class:`OutputCJSGTJPI`, o HTML e o motivo."""
