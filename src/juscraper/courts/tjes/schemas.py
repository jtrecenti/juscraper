"""Pydantic schemas for TJES scraper endpoints.

Wired em :mod:`juscraper.courts.tjes.client` desde o lote L1 do #165 —
:meth:`TJESScraper.cjsg_download` e :meth:`TJESScraper.cjpg_download`
validam kwargs via :class:`InputCJSGTJES` / :class:`InputCJPGTJES` com
``extra="forbid"`` herdado de :class:`SearchBase`.
"""
from __future__ import annotations

from datetime import date
from typing import ClassVar, Literal, get_args

from pydantic import field_validator, model_validator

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
    """Filtros comuns ao ``cjsg`` e ao ``cjpg`` do TJES.

    Os dois endpoints usam o mesmo backend Solr e aceitam os mesmos filtros;
    :class:`InputCJSGTJES` acrescenta ``core`` e ``jurisdicao``,
    :class:`InputCJPGTJES` acrescenta ``comarca``, e cada schema declara as
    ``ordenacao`` do seu core.

    Apenas filtro de ``data_julgamento_*`` — o backend Solr expoe um unico
    intervalo (``dataIni``/``dataFim``) mapeado para ``dt_juntada``. Nao ha
    filtro de data de publicacao; ``data_publicacao_*`` levanta
    ``TypeError`` em vez de ser silenciosamente descartado.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    busca_exata: bool = False
    relator: str | None = None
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
    """Accepted input for TJES ``cjsg`` / ``cjsg_download``.

    Endpoint Elasticsearch (Solr) DSL. Kwargs desconhecidos sao rejeitados
    por ``extra="forbid"`` herdado de :class:`SearchBase`.

    O parametro ``core`` e restrito aos cores de segundo grau; para primeiro
    grau (``pje1g``), use :class:`InputCJPGTJES`.

    ``relator`` e ``classe`` sao os nomes canonicos; ``magistrado`` e
    ``classe_judicial``, as chaves brutas do Solr, levantam ``TypeError``.

    ``ordenacao`` aceita as opcoes do seletor "Ordenacao" do portal, que
    dependem do ``core`` (:data:`ORDENACOES_POR_CORE`); ``None`` ordena por
    relevancia. Nos cores ``legado`` e ``turma_recursal_legado``, ``assunto``
    e ``jurisdicao`` levantam ``ValidationError``, e ``classe`` tambem no
    ``legado``: o core nao tem o campo.
    """

    core: CoreCJSG = "pje2g"
    # So no 2o grau: o core ``pje1g`` do ``cjpg`` nao tem o campo, e o valor
    # vira busca no texto (17/12/2026).
    jurisdicao: str | None = None
    ordenacao: OrdenacaoCJSG | None = None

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
    """Colunas compartilhadas entre ``cjsg`` e ``cjpg`` do TJES.

    Reflete ``tjes.parse.cjsg_parse`` apos renomeacoes canonicas
    (``nr_processo`` -> ``processo``, ``magistrado`` -> ``relator``,
    ``classe_judicial`` -> ``classe``, ``assunto_principal`` -> ``assunto``).
    ``dt_juntada`` (data da juntada do documento) e distinto de
    ``data_julgamento``; permanece como coluna propria.

    O texto da decisao depende do core: ``ementa`` e ``acordao`` no
    ``pje2g``; ``inteiro_teor`` no ``pje1g`` (sentencas do ``cjpg``) e no
    ``pje2g_mono`` (decisoes monocraticas do ``cjsg``), que nao trazem os
    outros dois.

    As colunas de nome (relator, orgao julgador, classe, assuntos, jurisdicao,
    comarca, competencia, localizacao, cargo) saem sem espaco nas pontas, que o
    indice guarda em parte dos nomes (``tjes.parse._COLUNAS_DE_NOME``).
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
    """Output do cjsg (2o grau) do TJES.

    Nos cores ``legado`` e ``turma_recursal_legado`` nao ha ``dt_juntada``:
    a data vem em ``data_julgamento``, e o ``legado`` traz tambem
    ``data_publicacao``. As demais colunas canonicas vem dos campos proprios
    de cada core (ver ``tjes.parse._CAMPOS_POR_CORE``).
    """


class InputCJPGTJES(_InputFiltrosTJES):
    """Accepted input for TJES ``cjpg`` / ``cjpg_download``.

    Endpoint Elasticsearch (Solr) de primeiro grau — sempre usa o core
    ``pje1g``, por isso o campo ``core`` nao existe aqui. Os filtros vem de
    :class:`_InputFiltrosTJES`.
    """

    # So no 1o grau: o core ``pje1g`` tem a comarca, e os de 2o grau, a ``jurisdicao``.
    comarca: str | None = None
    # Opcoes do core ``pje1g`` (ver ORDENACOES_POR_CORE).
    ordenacao: OrdenacaoCJPG | None = None


class OutputCJPGTJES(_OutputCJSGTJESBase):
    """Output do cjpg (1o grau) do TJES.

    As colunas do cjsg mais ``comarca``, que so o core ``pje1g`` traz. O
    codigo dela sai em ``id_comarca``, como os outros ``id_*`` do backend.
    """

    comarca: str | None = None
