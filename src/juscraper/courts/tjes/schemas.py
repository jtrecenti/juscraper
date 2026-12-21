"""Schemas do ``cjsg`` e do ``cjpg`` do TJES, no Solr da consulta de jurisprudência."""
from __future__ import annotations

from datetime import date
from typing import ClassVar, Literal, get_args

from pydantic import Field, field_validator, model_validator

from ...schemas import (
    DataJulgamentoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    TamanhoPagina,
)

# Opcoes do seletor "Ordenacao" do portal para cada core, capturadas em
# 15/11/2026 de ``assets/ConsultasPublicas-*.js``. Fora delas, a API responde
# HTTP 500 (campo inexistente no core) ou aceita sem ordenar (campo vazio no core).
_ORDENACAO_PJE = ("dt_juntada desc", "dt_juntada asc", "nr_processo asc", "nr_processo desc")
ORDENACOES_POR_CORE: dict[str, tuple[str, ...]] = {
    "pje1g": _ORDENACAO_PJE,
    "pje2g": _ORDENACAO_PJE,
    "pje2g_mono": _ORDENACAO_PJE,
    "legado": (
        "data_julgamento desc",
        "data_julgamento asc",
        "data_publicacao desc",
        "data_publicacao asc",
        "numero_processo_legado asc",
        "numero_processo_legado desc",
    ),
    "turma_recursal_legado": (
        "data_julgamento desc",
        "data_julgamento asc",
        "num_processo asc",
        "num_processo desc",
    ),
}

CoreCJSG = Literal["pje2g", "pje2g_mono", "legado", "turma_recursal_legado"]
OrdenacaoCJSG = Literal[
    "dt_juntada desc",
    "dt_juntada asc",
    "nr_processo asc",
    "nr_processo desc",
    "data_julgamento desc",
    "data_julgamento asc",
    "data_publicacao desc",
    "data_publicacao asc",
    "numero_processo_legado asc",
    "numero_processo_legado desc",
    "num_processo asc",
    "num_processo desc",
]
OrdenacaoCJPG = Literal["dt_juntada desc", "dt_juntada asc", "nr_processo asc", "nr_processo desc"]

# Filtro do schema -> campo do Solr em cada core. O filtro que o core nao tem
# fica de fora: o Solr trata o parametro desconhecido como busca no texto, e o
# schema o recusa. Os cores legados guardam o relator (e o
# ``turma_recursal_legado``, a classe) em outro campo, como no
# ``getRealFieldName`` do portal (``assets/ConsultasPublicas-*.js``). Em
# 18/12/2026, com "dano moral" no ``legado`` (38.482), "ADALTO DIAS TRISTÃO" em
# ``magistrado`` deu 7 de 50 linhas dele, e em ``nome_desembargador``, 50 de
# 50; ``classe_judicial=Apelação Cível`` deu 12.926, sem filtrar. No
# ``turma_recursal_legado``, ``classe_processo=Embargos de Declaração`` deu 34,
# todos da classe. As colunas de cada core estao em ``tjes.parse._CAMPOS_POR_CORE``.
# O download escreve cada filtro na ``q`` (``tjes.download._clausula_do_filtro``),
# e nao no parametro do campo, que o servidor apara antes de comparar.
_CAMPOS_PJE = {
    "relator": "magistrado",
    "orgao_julgador": "orgao_julgador",
    "classe": "classe_judicial",
    "assunto": "lista_assunto",
}
CAMPOS_POR_CORE: dict[str, dict[str, str]] = {
    "pje1g": _CAMPOS_PJE | {"comarca": "comarca"},
    "pje2g": _CAMPOS_PJE | {"jurisdicao": "jurisdicao"},
    "pje2g_mono": _CAMPOS_PJE | {"jurisdicao": "jurisdicao"},
    "legado": {"relator": "nome_desembargador", "orgao_julgador": "orgao_julgador"},
    "turma_recursal_legado": {"relator": "nome_juiz", "orgao_julgador": "orgao_julgador", "classe": "classe_processo"},
}
_FILTROS_DO_CJSG = ("relator", "orgao_julgador", "classe", "assunto", "jurisdicao")


class _InputFiltrosTJES(SearchBase, DataJulgamentoMixin, RetomadaMixin):
    """Filtros comuns ao ``cjsg`` e ao ``cjpg`` do TJES; a data de julgamento vale para ``dt_juntada``."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    busca_exata: bool = Field(default=False, description='Põe o termo entre aspas, como a "Busca Exata" do portal.')
    relator: str | None = Field(default=None, description="Nome exato, em maiúsculas, como na coluna ``relator``.")
    orgao_julgador: str | None = None
    classe: str | None = None
    assunto: str | None = None
    tamanho_pagina: TamanhoPagina = 20

    @field_validator(
        "relator", "orgao_julgador", "classe", "assunto", "jurisdicao", "comarca", mode="before", check_fields=False
    )
    @classmethod
    def _nome_aparado(cls, valor: object) -> object:
        # Em branco é o mesmo que sem o filtro; o download pede o nome com e sem
        # espaço nas pontas (``tjes.download._clausula_do_filtro``).
        return valor.strip() or None if isinstance(valor, str) else valor


class InputCJSGTJES(_InputFiltrosTJES):
    """Filtros do ``cjsg`` do TJES.

    Cada core tem seus filtros e suas ordenações; o filtro ou a ordenação que
    o core não tem levanta ``ValidationError``, porque o Solr o trataria como
    busca no texto.
    """

    core: CoreCJSG = Field(
        default="pje2g",
        description="``pje2g`` traz os acórdãos e ``pje2g_mono``, as decisões monocráticas; ``legado`` e "
        "``turma_recursal_legado``, as bases antigas do Tribunal e da Turma Recursal, filtram só ``relator`` e "
        "``orgao_julgador`` (e ``classe``, na Turma Recursal). Para o 1º grau, ``cjpg``.",
    )
    # So no 2o grau: o core ``pje1g`` do ``cjpg`` nao tem o campo, e o valor
    # vira busca no texto (17/12/2026).
    jurisdicao: str | None = Field(default=None, description="Só nos cores ``pje2g`` e ``pje2g_mono``.")
    ordenacao: OrdenacaoCJSG | None = Field(
        default=None,
        description="Sem valor, por relevância. Por core, em ``asc`` ou ``desc``: ``dt_juntada`` e "
        "``nr_processo`` no ``pje2g`` e no ``pje2g_mono``; ``data_julgamento``, ``data_publicacao`` e "
        "``numero_processo_legado`` no ``legado``; ``data_julgamento`` e ``num_processo`` no "
        "``turma_recursal_legado``.",
    )

    @field_validator("core", mode="before")
    @classmethod
    def _core_de_segundo_grau(cls, core: object) -> object:
        """Antes do ``Literal``, para a mensagem apontar o ``cjpg`` a quem pede ``pje1g``."""
        cores = get_args(CoreCJSG)
        if core not in cores:
            raise ValueError(
                f"cjsg nao suporta core={core!r}. Use um de: {', '.join(sorted(cores))}. "
                "Para primeiro grau (pje1g), use cjpg()."
            )
        return core

    @model_validator(mode="after")
    def _ordenacao_do_core(self) -> InputCJSGTJES:
        aceitas = ORDENACOES_POR_CORE[self.core]
        if self.ordenacao is not None and self.ordenacao not in aceitas:
            raise ValueError(
                f"ordenacao={self.ordenacao!r} nao existe no core {self.core!r}. "
                f"Use uma de: {', '.join(aceitas)}."
            )
        return self

    @model_validator(mode="after")
    def _filtros_do_core(self) -> InputCJSGTJES:
        campos = CAMPOS_POR_CORE[self.core]
        sem_campo = [filtro for filtro in _FILTROS_DO_CJSG if getattr(self, filtro) and filtro not in campos]
        if sem_campo:
            raise ValueError(
                f"{', '.join(sem_campo)} nao existe(m) no core {self.core!r}: o valor viraria busca no texto. "
                f"Filtros do core: {', '.join(campos)}."
            )
        return self


class _OutputCJSGTJESBase(OutputCJSGBase, OutputRelatoriaMixin):
    """Colunas comuns ao ``cjsg`` e ao ``cjpg`` do TJES.

    ``dt_juntada`` (juntada do documento) é distinta de ``data_julgamento``. O
    texto sai em ``ementa`` e ``acordao`` no ``pje2g`` e em ``inteiro_teor`` no
    ``pje1g`` e no ``pje2g_mono``.
    """

    classe: str | None = None
    classe_judicial_sigla: str | None = None
    assunto: str | None = None
    jurisdicao: str | None = None
    competencia: str | None = None
    dt_juntada: date | str | None = None
    id: str | int | None = None
    acordao: str | None = None
    inteiro_teor: str | None = None
    lista_assunto: str | None = None
    localizacao: str | None = None
    cargo_julgador: str | None = None


class OutputCJSGTJES(_OutputCJSGTJESBase, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJESScraper.cjsg`.

    Nos cores legados, a data vem em ``data_julgamento``, sem ``dt_juntada``, e
    o ``legado`` traz também ``data_publicacao``.
    """


class InputCJPGTJES(_InputFiltrosTJES):
    """Filtros do ``cjpg`` do TJES, sempre no core ``pje1g``."""

    # So no 1o grau: o core ``pje1g`` tem a comarca, e os de 2o grau, a ``jurisdicao``.
    comarca: str | None = Field(default=None, description="Com acento, como na coluna ``comarca``: ``Vitória``.")
    # Opcoes do core ``pje1g`` (ver ORDENACOES_POR_CORE).
    ordenacao: OrdenacaoCJPG | None = Field(default=None, description="Sem valor, por relevância.")


class OutputCJPGTJES(_OutputCJSGTJESBase):
    """Colunas de :meth:`TJESScraper.cjpg`: as do ``cjsg`` mais ``comarca`` e o código dela, ``id_comarca``."""

    comarca: str | None = None
