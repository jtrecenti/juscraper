"""Schemas pydantic do ``cpopg`` e do ``cposg`` do TRF1 (consulta pública do PJe, API JSON)."""
from __future__ import annotations

from ...schemas import OutputCnjConsultaBase
from .._pje_api.schemas import CamposProcessoPJe, CnjInputPJe


class InputCpopgTRF1(CnjInputPJe):
    """Entrada aceita por :meth:`TRF1Scraper.cpopg`."""


class InputCposgTRF1(CnjInputPJe):
    """Entrada aceita por :meth:`TRF1Scraper.cposg`."""


class OutputCpopgTRF1(OutputCnjConsultaBase, CamposProcessoPJe):
    """Colunas de :meth:`TRF1Scraper.cpopg`; a linha só com ``id_cnj`` fica fora."""


class OutputCposgTRF1(OutputCnjConsultaBase, CamposProcessoPJe):
    """Colunas de :meth:`TRF1Scraper.cposg`; a linha só com ``id_cnj`` fica fora."""
