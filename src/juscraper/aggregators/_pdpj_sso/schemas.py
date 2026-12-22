"""Schema pydantic compartilhado pelo ``auth_govbr`` de JusBR e PDPJ."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class InputAuthGovbrBase(BaseModel):
    """Campos do ``auth_govbr`` que :class:`~juscraper.aggregators._pdpj_sso.mixin.PdpjSsoMixin` lê.

    O schema de cada agregador herda daqui.
    """

    timeout: float = Field(default=300.0, gt=0)
    salvar: bool = True
    navegador: str | None = None

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )
