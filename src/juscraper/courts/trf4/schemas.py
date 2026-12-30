"""Schemas do ``cjsg`` e do ``cjpg`` do TRF4."""
from __future__ import annotations

from typing import ClassVar

from pydantic import Field

from ...schemas import NomeOuLista
from ...schemas.cjsg import OutputCJPGBase
from .._eproc.trf_schemas import (
    DESCRICAO_DO_TIPO,
    InputCJSGEprocTRF,
    InputEprocTRFBase,
    OutputCJSGEprocTRF,
    OutputEprocTRF,
)


class InputCJSGTRF4(InputCJSGEprocTRF):  # pylint: disable=too-many-ancestors  # filtros por mixins
    """Filtros de :meth:`TRF4Scraper.cjsg`."""

    TIPOS_DOCUMENTO: ClassVar[dict[str, str]] = {
        "Acórdão": "1",
        "Decisão monocrática": "2",
        "Despacho/Decisão da Vice-Presidência": "4",
    }

    tipo_documento: NomeOuLista = Field(
        default=None,
        description=f"{DESCRICAO_DO_TIPO}: {', '.join(TIPOS_DOCUMENTO)}. Sem valor, todos.",
    )


class InputCJPGTRF4(InputEprocTRFBase):
    """Filtros de :meth:`TRF4Scraper.cjpg`."""

    @property
    def filtros_da_busca(self) -> dict[str, str | list[str]]:
        """Só as varas federais, com o termo procurado no texto da sentença."""
        return {"selOrigem[]": ["4"], "rdoCampo": "I"}


class OutputCJSGTRF4(OutputCJSGEprocTRF):
    """Colunas de :meth:`TRF4Scraper.cjsg`."""


class OutputCJPGTRF4(OutputEprocTRF, OutputCJPGBase):
    """Colunas de :meth:`TRF4Scraper.cjpg`."""
