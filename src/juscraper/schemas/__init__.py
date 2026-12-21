"""Shared pydantic schemas for juscraper public APIs (refs #93)."""
from .cjsg import OutputCJSGBase, SearchBase
from .consulta import CnjInputBase, IdCnjDoLote, NumeroDeProcessoConferido, OutputCnjConsultaBase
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
    UmaDataSoMixin,
)
from .types import (
    BuscarEm,
    DataConvertida,
    IdFiltro,
    InteiroSemBool,
    NomeOuLista,
    PaginasNormalizadas,
    SemItemVazio,
    TamanhoPagina,
)

__all__ = [
    "AutoChunkMixin",
    "BuscarEm",
    "CnjInputBase",
    "CountOnlyMixin",
    "DataConvertida",
    "DataJulgamentoMixin",
    "DataPublicacaoMixin",
    "DiretorioMixin",
    "DownloadPecasMixin",
    "IdCnjDoLote",
    "IdFiltro",
    "InteiroSemBool",
    "NomeOuLista",
    "NumeroDeProcessoConferido",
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
    "UmaDataSoMixin",
]
