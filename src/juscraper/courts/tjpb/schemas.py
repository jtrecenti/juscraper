"""Schemas do ``cjsg`` e do ``baixar_acordaos`` do TJPB."""
from __future__ import annotations

from datetime import date
from typing import ClassVar, Literal

from pydantic import Field

from ...schemas import (
    AutoChunkMixin,
    DataJulgamentoMixin,
    OutputCJSGBase,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJPBScraper``.
IdOrigem = Literal["8", "2", "8,2"]


class InputCJSGTJPB(SearchBase, DataJulgamentoMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros de :meth:`TJPBScraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    numero_processo: str | None = Field(default=None, description="Número CNJ do processo.")
    id_classe: str | None = Field(default=None, description="ID interno da classe judicial no PJe.")
    id_orgao_julgador: str | None = Field(default=None, description="ID interno do órgão julgador no PJe.")
    id_relator: str | None = Field(default=None, description="ID interno do relator no PJe.")
    # Valores de ``ids_jurisdicoes`` em ``/api/pje/origens/list``. A lista separada
    # por vírgula é o formato do próprio backend, não uma lista do usuário.
    id_origem: IdOrigem = Field(
        default="8,2",
        description="``8`` turmas recursais, ``2`` Tribunal Pleno e câmaras, ``8,2`` as duas. O índice "
        "quase não marca a origem das turmas (13 decisões com ``8`` em 17/12/2026): para elas, use "
        "``id_orgao_julgador``.",
    )
    decisoes: bool = Field(
        default=False,
        description="Só as decisões monocráticas, sem os acórdãos (o seletor ``Decisões Monocráticas`` do portal).",
    )


class OutputCJSGTJPB(OutputCJSGBase):
    """Colunas de :meth:`TJPBScraper.cjsg`, tudo o que a busca do portal entrega."""

    data_documento: date | None = None
    # Vazia em toda linha: a busca do portal não diz de quem é a decisão.
    instancia: Instancia | None = None
    id_documento: str | None = None


class InputBaixarAcordaosTJPB(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJPBScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJPB(OutputBaixarAcordaosBase, OutputCJSGTJPB):
    """Colunas de :meth:`TJPBScraper.baixar_acordaos`: as do :class:`OutputCJSGTJPB`, o HTML e o motivo."""
