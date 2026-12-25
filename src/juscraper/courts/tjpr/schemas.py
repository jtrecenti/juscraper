"""Schemas do ``cjsg`` e do ``baixar_acordaos`` do TJPR."""
from __future__ import annotations

from pydantic import ConfigDict, Field, StrictBool, field_validator

from ...schemas import (
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    OutputCJSGBase,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    TabelaDeEntrada,
)


def exigir_bool_incluir_corte_idh(valor: object) -> None:
    """Recusa ``incluir_corte_idh`` que não é ``bool``, com ``TypeError``.

    O parser usa a verdade do Python, e ``"false"`` ligaria a opção. Chamada
    pelo validator de :class:`InputCJSGTJPR` e por ``TJPRScraper.cjsg_parse``,
    que não tem schema. ``TypeError`` não vira ``ValidationError`` no pydantic,
    e o tipo levantado continua o de antes do schema.
    """
    if not isinstance(valor, bool):
        raise TypeError(f"incluir_corte_idh deve ser bool, recebeu {type(valor).__name__}.")


class InputCJSGTJPR(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros de :meth:`TJPRScraper.cjsg`."""

    # Não vai na requisição: está no schema para entrar na identidade da pasta de ``retomada``.
    incluir_corte_idh: StrictBool = Field(
        default=False,
        description="Mantém os precedentes da Corte IDH que o portal mistura à tabela; neles, os filtros de data "
        "não valem. Só no ``cjsg``.",
    )
    incluir_inteiro_teor: StrictBool = Field(
        default=False,
        description="Traz o texto inteiro de cada decisão na coluna ``inteiro_teor``, que vem no mesmo pedido das "
        "ementas completas.",
    )

    @field_validator("incluir_corte_idh", mode="before")
    @classmethod
    def _incluir_corte_idh_bool(cls, valor: object) -> object:
        exigir_bool_incluir_corte_idh(valor)
        return valor


class OutputCJSGTJPR(OutputCJSGBase, OutputRelatoriaMixin):
    """Colunas de :meth:`TJPRScraper.cjsg`."""

    # Opcional só por causa das linhas da Corte IDH, que não têm processo.
    processo: str | None = None  # type: ignore[assignment]
    id_documento: str | None = None
    tipo_decisao: str | None = None
    url_documento: str | None = None
    inteiro_teor: str | None = None
    fonte: str | None = None
    caso: str | None = None


class InputBaixarAcordaosTJPR(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`TJPRScraper.baixar_acordaos`."""

    cjsg: TabelaDeEntrada

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarAcordaosTJPR(OutputCJSGTJPR):
    """Colunas de :meth:`TJPRScraper.baixar_acordaos`: as do :class:`OutputCJSGTJPR`, o arquivo e o motivo."""

    caminho_acordao: str | None = None
    motivo_falha: str | None = None
