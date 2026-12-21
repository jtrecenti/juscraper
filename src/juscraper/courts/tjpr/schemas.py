"""Schemas do ``cjsg`` do TJPR."""
from __future__ import annotations

from pydantic import Field, StrictBool, field_validator

from ...schemas import (
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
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
    """Filtros do ``cjsg`` do TJPR.

    ``incluir_corte_idh`` não entra na requisição: o ``cjsg`` o passa ao schema
    para que entre na identidade da pasta de ``retomada``.
    """

    incluir_corte_idh: StrictBool = Field(
        default=False,
        description="Mantém os precedentes da Corte IDH que o portal mistura à tabela, com as colunas "
        "``fonte`` e ``caso``; neles, ``processo``, ``orgao_julgador`` e ``relator`` vêm vazios, e os "
        "filtros de data não valem. Só no ``cjsg``.",
    )

    @field_validator("incluir_corte_idh", mode="before")
    @classmethod
    def _incluir_corte_idh_bool(cls, valor: object) -> object:
        exigir_bool_incluir_corte_idh(valor)
        return valor


class OutputCJSGTJPR(OutputCJSGBase, OutputRelatoriaMixin):
    """Colunas de :meth:`TJPRScraper.cjsg`, sem ``data_publicacao``.

    ``fonte`` e ``caso`` só aparecem com ``incluir_corte_idh=True``.
    """

    # Opcional só por causa das linhas da Corte IDH, que não têm processo.
    processo: str | None = None  # type: ignore[assignment]
    fonte: str | None = None
    caso: str | None = None
