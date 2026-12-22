"""Bases dos schemas das buscas de jurisprudência (``cjsg`` e ``cjpg``)."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict

from .mixins import PaginasMixin


class SearchBase(PaginasMixin):
    """Filtros mínimos de toda busca de jurisprudência (``cjsg`` e ``cjpg``)."""

    # ``paginas`` vem de :class:`PaginasMixin`, a fonte única do contrato
    # ``int | list[int] | range | None``, que os agregadores sem ``pesquisa``
    # também herdam (:class:`InputListarProcessosDataJud`).
    #
    # Sem filtros de data, de propósito: nem todo tribunal tem
    # ``data_julgamento_*`` ou ``data_publicacao_*``. Quem tem compõe
    # :class:`DataJulgamentoMixin` e :class:`DataPublicacaoMixin`, de
    # :mod:`juscraper.schemas.mixins`.

    pesquisa: str

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class OutputCJSGBase(BaseModel):
    """Colunas comuns a todo ``cjsg``."""

    processo: str
    ementa: str | None = None
    data_julgamento: date | str | None = None

    model_config = ConfigDict(extra="allow")
