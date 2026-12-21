"""Schemas pydantic da busca de jurisprudência do eproc do TJSP: os filtros que ele entende e as colunas que ele dá.

São as bases dos schemas públicos do ``cjpg`` e do ``cjsg`` do TJSP
(:mod:`juscraper.courts.tjsp.schemas`), que juntam a eles os do eSAJ e o
``fonte``. A coleta do eproc valida a entrada por eles, e a pasta de
``retomada`` dele guarda só esses campos.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ....schemas import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ....schemas.cjsg import OutputCJSGBase


class InputCJPGEprocTJSP(SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros do ``cjpg`` que o eproc entende: termo, processo e intervalo de julgamento.

    ``id_processo`` vai em ``txtProcesso``, com ou sem máscara. Sem
    ``data_julgamento_inicio``, a busca começa em 01/01/2025, antes da primeira
    decisão do eproc do TJSP (31/03/2025).
    """

    pesquisa: str = ""
    id_processo: str | None = None


class InputCJSGEprocTJSP(SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros do ``cjsg`` que o eproc entende: termo, processo, instância, tipo de decisão e julgamento.

    ``numero_recurso`` vai em ``txtProcesso``; no eproc, o recurso guarda o CNJ
    do processo de origem. ``baixar_sg`` escolhe o 2º grau (``True``) ou o
    Colégio Recursal (``False``), e ``tipo_decisao``, o acórdão ou a decisão
    monocrática.
    """

    numero_recurso: str | None = None
    baixar_sg: bool = Field(default=True, description="``True`` busca no segundo grau; ``False``, no colégio recursal.")
    tipo_decisao: Literal["acordao", "monocratica"] = "acordao"


class OutputCJPGEprocTJSP(BaseModel):
    """Colunas de uma linha do ``cjpg`` do TJSP vinda do eproc.

    ``vara`` é o órgão julgador da página e ``relator``, o magistrado, como no
    eSAJ. O eproc traz o julgamento e a publicação, em vez da disponibilização
    do eSAJ, e ``tipo_documento`` diz se é sentença ou decisão monocrática.
    """

    id_processo: str
    id_jurisprudencia: str | None = None
    classe: str | None = None
    tipo_documento: str | None = None
    vara: str | None = None
    relator: str | None = None
    data_julgamento: date | str | None = None
    data_publicacao: date | str | None = None
    decisao: str | None = None

    model_config = ConfigDict(extra="allow")


class OutputCJSGEprocTJSP(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de uma linha do ``cjsg`` do TJSP vinda do eproc.

    ``processo`` é o CNJ sem o sufixo ``/TJSP``; ``classe``, o nome da classe
    sem a sigla; ``tipo_documento``, ``"Acórdão"`` ou ``"Decisão monocrática"``.
    """

    id_jurisprudencia: str | None = None
    classe: str | None = None
    tipo_documento: str | None = None
    relator_para_acordao: str | None = None
    decisao: str | None = None
