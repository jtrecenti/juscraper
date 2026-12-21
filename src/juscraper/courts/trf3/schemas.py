"""Schemas pydantic do ``cpopg`` e do ``cposg`` do TRF3 (campos de :mod:`juscraper.courts._pje_api.schemas`)."""
from __future__ import annotations

from pydantic import ConfigDict

from ...schemas import OutputCnjConsultaBase
from .._pje_api.schemas import CamposProcessoPJe, CnjInputPJe


class InputCpopgTRF3(CnjInputPJe):
    """Entrada aceita por :meth:`TRF3Scraper.cpopg`."""


class InputCposgTRF3(CnjInputPJe):
    """Entrada aceita por :meth:`TRF3Scraper.cposg`."""


class OutputCpopgTRF3(OutputCnjConsultaBase, CamposProcessoPJe):
    """Uma linha do DataFrame de :meth:`TRF3Scraper.cpopg`; a linha só com ``id_cnj`` fica fora."""

    model_config = ConfigDict(extra="allow")


class OutputCposgTRF3(OutputCnjConsultaBase, CamposProcessoPJe):
    """Uma linha do DataFrame de :meth:`TRF3Scraper.cposg`; a linha só com ``id_cnj`` fica fora.

    ``orgao_julgador_colegiado`` traz a turma e ``orgao_julgador``, o gabinete do relator.
    """

    model_config = ConfigDict(extra="allow")
