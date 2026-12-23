"""Schemas pydantic da busca de jurisprudência do eproc do TJSP: os filtros que ele entende e as colunas que ele dá.

São as bases dos schemas públicos do ``cjpg`` e do ``cjsg`` do TJSP
(:mod:`juscraper.courts.tjsp.schemas`), que juntam a eles os do eSAJ e o
``fonte``. A coleta do eproc valida a entrada por eles, e a pasta de
``retomada`` dele guarda só esses campos.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ....common.opcoes import PELO_NOME_DA_OPCAO
from ....schemas import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    NomeOuLista,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ....schemas.cjsg import OutputCJSGBase

CAMPOS_DOS_FILTROS: Mapping[str, Mapping[str, str]] = {
    "cjpg": {
        "assunto_eproc": "assunto_principal",
        "classe_eproc": "classe_processo_facet",
        "vara_eproc": "des_orgao",
        "relator_eproc": "relator",
    },
    "cjsg": {
        "assunto_eproc": "assunto_principal",
        "classe_eproc": "classe_processo_facet",
        "orgao_julgador_eproc": "des_orgao",
        "relator_eproc": "relator",
    },
}
"""Filtro público -> campo da faceta, por endpoint."""


class _FiltrosPeloNome(BaseModel):
    """Os filtros do eproc pelo nome da opção, comuns ao ``cjpg`` e ao ``cjsg``."""

    # O sufixo ``_eproc`` os separa de ``classe``, ``assunto``, ``relator`` e ``vara``, que recebem os ids do eSAJ e
    # aceitam vários separados por vírgula: o nome do assunto pode ter vírgula.

    assunto_eproc: NomeOuLista = Field(
        default=None,
        description=f"No eproc (``fonte=\"eproc\"``), o assunto principal, {PELO_NOME_DA_OPCAO}: um nome ou uma lista, "
        "que traz as decisões de qualquer um. O mesmo tema costuma ter vários nomes; os que existem, com as "
        "contagens, saem de ``listar_facetas_eproc()``.",
    )
    classe_eproc: NomeOuLista = Field(
        default=None, description=f"No eproc, a classe, {PELO_NOME_DA_OPCAO}, como ``assunto_eproc``."
    )


class InputCJPGEprocTJSP(
    SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin, _FiltrosPeloNome,
):
    """Filtros do ``cjpg`` do TJSP que o eproc entende; base de :class:`InputCJPGTJSP`."""

    pesquisa: str = ""
    id_processo: str | None = None
    vara_eproc: NomeOuLista = Field(
        default=None,
        description=f"No eproc, a vara (a coluna ``vara``), {PELO_NOME_DA_OPCAO}, como ``assunto_eproc``.",
    )
    relator_eproc: NomeOuLista = Field(
        default=None,
        description=f"No eproc, o magistrado que deu a decisão (a coluna ``relator``), {PELO_NOME_DA_OPCAO}, como "
        "``assunto_eproc``.",
    )
    tipo_decisao: Literal["sentenca", "monocratica"] | None = Field(
        default=None,
        description='No eproc, ``"sentenca"`` ou ``"monocratica"`` (as demais decisões do juiz); ``None``, as duas. '
        "Só com ``fonte=\"eproc\"``.",
    )


class InputCJSGEprocTJSP(
    SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin, _FiltrosPeloNome,
):
    """Filtros do ``cjsg`` do TJSP que o eproc entende; base de :class:`InputCJSGTJSP`."""

    numero_recurso: str | None = None
    baixar_sg: bool = Field(default=True, description="``True`` busca no segundo grau; ``False``, no colégio recursal.")
    tipo_decisao: Literal["acordao", "monocratica"] = "acordao"
    orgao_julgador_eproc: NomeOuLista = Field(
        default=None,
        description=f"No eproc, o órgão julgador (a coluna ``orgao_julgador``), {PELO_NOME_DA_OPCAO}, como "
        "``assunto_eproc``.",
    )
    relator_eproc: NomeOuLista = Field(
        default=None, description=f"No eproc, o relator, {PELO_NOME_DA_OPCAO}, como ``assunto_eproc``."
    )


class OutputCJPGEprocTJSP(BaseModel):
    """Colunas das linhas do eproc em :meth:`TJSPScraper.cjpg`."""

    id_processo: str
    id_jurisprudencia: str | None = None
    classe: str | None = None
    tipo_documento: str | None = None
    vara: str | None = None
    relator: str | None = None
    data_julgamento: date | None = None
    data_publicacao: date | None = None
    decisao: str | None = None

    model_config = ConfigDict(extra="allow")


class OutputCJSGEprocTJSP(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas das linhas do eproc em :meth:`TJSPScraper.cjsg`."""

    id_jurisprudencia: str | None = None
    classe: str | None = None
    tipo_documento: str | None = None
    relator_para_acordao: str | None = None
    decisao: str | None = None
