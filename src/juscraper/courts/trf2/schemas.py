"""Schemas do ``cjsg`` do TRF2."""
from __future__ import annotations

from typing import ClassVar

from pydantic import Field

from ...schemas import NomeOuLista
from .._eproc.trf_schemas import (
    DESCRICAO_DO_TIPO,
    InputCJSGEprocTRF,
    OutputCJSGEprocTRF,
)


class InputCJSGTRF2(InputCJSGEprocTRF):  # pylint: disable=too-many-ancestors  # filtros por mixins
    """Filtros de :meth:`TRF2Scraper.cjsg`."""

    # "Sentença" não está no formulário, mas o portal a aceita, e lista 18 junto das turmas recursais. "Súmula"
    # está, sem nenhum documento (26/12/2026).
    TIPOS_DOCUMENTO: ClassVar[dict[str, str]] = {
        "Acórdão": "1",
        "Decisão monocrática": "2",
        "Súmula": "3",
        "Despacho/Decisão da Vice-Presidência": "4",
        "Sentença": "5",
    }

    tipo_documento: NomeOuLista = Field(
        default=None,
        description=f"{DESCRICAO_DO_TIPO}: {', '.join(TIPOS_DOCUMENTO)}. Sem valor, todos. O portal não tinha nenhuma "
        "súmula em 26/12/2026, e as sentenças são as poucas que ele guarda junto das turmas recursais.",
    )


class OutputCJSGTRF2(OutputCJSGEprocTRF):
    """Colunas de :meth:`TRF2Scraper.cjsg`."""
