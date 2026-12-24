"""Schema pydantic compartilhado pelo ``auth_govbr`` de JusBR e PDPJ."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class InputAuthGovbrBase(BaseModel):
    """Filtros comuns ao ``auth_govbr`` do JusBR e do PDPJ, base de ``PdpjSsoMixin.INPUT_AUTH_GOVBR``."""

    timeout: float = Field(default=300.0, gt=0)
    salvar: bool = True
    navegador: str | None = None
    manter_login: bool = False

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )
