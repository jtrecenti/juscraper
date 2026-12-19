"""Shared pydantic schemas for juscraper public APIs (refs #93)."""
from .cjsg import OutputCJSGBase, SearchBase
from .consulta import CnjInputBase, OutputCnjConsultaBase
from .mixins import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    DownloadPecasMixin,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    PaginasMixin,
    RetomadaMixin,
)
from .types import BuscarEm, IdFiltro, InteiroSemBool, PaginasNormalizadas, SemItemVazio, TamanhoPagina

__all__ = [
    "AutoChunkMixin",
    "BuscarEm",
    "CnjInputBase",
    "CountOnlyMixin",
    "DataJulgamentoMixin",
    "DataPublicacaoMixin",
    "DiretorioMixin",
    "DownloadPecasMixin",
    "IdFiltro",
    "InteiroSemBool",
    "OutputCJSGBase",
    "OutputCnjConsultaBase",
    "OutputDataPublicacaoMixin",
    "OutputRelatoriaMixin",
    "PaginasMixin",
    "PaginasNormalizadas",
    "RetomadaMixin",
    "SearchBase",
    "SemItemVazio",
    "TamanhoPagina",
]
