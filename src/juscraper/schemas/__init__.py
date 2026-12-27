"""Shared pydantic schemas for juscraper public APIs (refs #93)."""
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

from .cjsg import OutputCJPGBase, OutputCJSGBase, SearchBase
from .mixins import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    DownloadPecasMixin,
    EntradaEstrita,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    PaginasMixin,
    RetomadaMixin,
    SaidaAberta,
    UmaDataSoMixin,
)
from .types import (
    BuscarEm,
    DataConvertida,
    IdFiltro,
    InteiroPositivo,
    InteiroSemBool,
    NomeOuLista,
    NoneUsaOPadrao,
    PaginasNormalizadas,
    SemItemVazio,
    TabelaDeEntrada,
    TamanhoPagina,
)

if TYPE_CHECKING:
    from .consulta import (
        CnjInputBase,
        IdCnjDoLote,
        InputVinculos,
        NumeroDeProcessoConferido,
        OutputCnjConsultaBase,
        OutputVinculos,
    )
else:
    _CONSULTA = frozenset({
        "CnjInputBase",
        "IdCnjDoLote",
        "InputVinculos",
        "NumeroDeProcessoConferido",
        "OutputCnjConsultaBase",
        "OutputVinculos",
    })

    def __getattr__(nome: str) -> object:
        """Carrega os schemas de consulta processual (CNJ/vínculos) só no primeiro uso."""
        if nome in _CONSULTA:
            valor = getattr(import_module("juscraper.schemas.consulta"), nome)
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


def __dir__() -> list[str]:
    """Lista os símbolos públicos de ``juscraper.schemas`` antes do primeiro acesso."""
    return sorted({*globals(), *__all__})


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
    "EntradaEstrita",
    "IdCnjDoLote",
    "IdFiltro",
    "InputVinculos",
    "InteiroPositivo",
    "InteiroSemBool",
    "NomeOuLista",
    "NoneUsaOPadrao",
    "NumeroDeProcessoConferido",
    "OutputCJPGBase",
    "OutputCJSGBase",
    "OutputCnjConsultaBase",
    "OutputDataPublicacaoMixin",
    "OutputRelatoriaMixin",
    "OutputVinculos",
    "PaginasMixin",
    "PaginasNormalizadas",
    "RetomadaMixin",
    "SaidaAberta",
    "SearchBase",
    "SemItemVazio",
    "TabelaDeEntrada",
    "TamanhoPagina",
    "UmaDataSoMixin",
]
