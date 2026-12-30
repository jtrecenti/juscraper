"""Schemas do ``cjsg`` e do ``cjpg`` do TJES, no Solr da consulta de jurisprudência."""

from __future__ import annotations

from datetime import date, datetime
from typing import ClassVar, Literal, Self, get_args

from pydantic import Field, field_validator, model_validator

from ...common.identidade import CORES_SEM_RENOMEAR
from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...schemas import (
    CountOnlyMixin,
    DataConvertida,
    DataJulgamentoMixin,
    OutputCJPGBase,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    TamanhoPagina,
)
from ...schemas.cjsg import Instancia, InstanciasMixin, TipoDaDecisao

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

# Filtro ou propriedade do schema -> campo do Solr em cada core. O filtro que o core nao tem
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
    "pje2g": _CAMPOS_PJE | {"jurisdicao_da_instancia": "jurisdicao"},
    "pje2g_mono": _CAMPOS_PJE | {"jurisdicao_da_instancia": "jurisdicao"},
    "legado": {"relator": "nome_desembargador", "orgao_julgador": "orgao_julgador"},
    "turma_recursal_legado": {"relator": "nome_juiz", "orgao_julgador": "orgao_julgador", "classe": "classe_processo"},
}
Jurisdicao = Literal["Tribunal de Justiça", "Turma Recursal"]
#: A ``jurisdicao`` dos cores do PJe que separa as instâncias: em 26/12/2026, as duas somavam os 254.696 acórdãos do
#: ``pje2g`` e as 112.582 monocráticas do ``pje2g_mono``.
JURISDICAO_DA_INSTANCIA: dict[Instancia, Jurisdicao] = {
    "segundo_grau": "Tribunal de Justiça", "turma_recursal": "Turma Recursal",
}
_FILTROS_DO_CJSG = ("relator", "orgao_julgador", "classe", "assunto")


def filtro_de_data(core: str) -> str:
    """A data que o portal filtra no ``core``, sem o sufixo do limite: a do julgamento só nas bases antigas."""
    # Em 26/12/2026, "dano moral" com março de 2014 trouxe nelas 50 de 50 decisões julgadas no mês, 29 delas publicadas
    # fora dele no ``legado``.
    return "data_julgamento" if core in CORES_SEM_RENOMEAR["TJES", "cjsg"] else "data_juntada"


def _lista(itens: tuple[str, ...]) -> str:
    """``a``, ``b`` e ``c``."""
    nomes = [f"``{item}``" for item in itens] or ["nenhum"]
    return ", ".join(nomes[:-1]) + " e " + nomes[-1] if len(nomes) > 1 else nomes[0]


# O portal usa 20 por página; páginas maiores são menos pedidos. Em 25/12/2026, a
# de 250 veio em 2,3 s no ``cjsg`` (18,5 MB) e em 3,6 s no ``cjpg`` (12,5 MB).
TAMANHO_PAGINA_PADRAO = 250


def _por_core(valores: dict[str, tuple[str, ...]]) -> str:
    """Os valores de cada core do ``cjsg``, juntando os cores de valores iguais, para a descrição do filtro."""
    cores_por_valores: dict[tuple[str, ...], list[str]] = {}
    for core in get_args(CoreCJSG):
        cores_por_valores.setdefault(valores.get(core, ()), []).append(f"``{core}``")
    return "; ".join(f"{_lista(itens)} no {' e no '.join(cores)}" for itens, cores in cores_por_valores.items())


_LISTA_CORTADA = (
    "A lista do portal traz até 100 nomes, os de mais decisões; quando ela chega a 100, o nome fora dela vai como "
    "veio, com aviso se a busca não trouxer nada."
)


class _InputFiltrosTJES(SearchBase, CountOnlyMixin, RetomadaMixin):
    """Filtros comuns ao ``cjsg`` e ao ``cjpg`` do TJES."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    data_juntada_inicio: DataConvertida = None
    data_juntada_fim: DataConvertida = None

    busca_exata: bool = Field(default=False, description='Põe o termo entre aspas, como a "Busca Exata" do portal.')
    relator: str | None = Field(
        default=None, description=f"Nome, como na coluna ``relator``, {PELO_NOME_DA_OPCAO}. {_LISTA_CORTADA}"
    )
    orgao_julgador: str | None = Field(
        default=None, description=f"Nome, como na coluna ``orgao_julgador``, {PELO_NOME_DA_OPCAO}. {_LISTA_CORTADA}"
    )
    classe: str | None = Field(
        default=None,
        description=f"Nome, como na coluna ``classe``, {PELO_NOME_DA_OPCAO}. {_LISTA_CORTADA} "
        "No core ``turma_recursal_legado`` do ``cjsg``, o portal não publica a lista: a classe vai como foi escrita.",
    )
    assunto: str | None = Field(
        default=None, description=f"Nome de um assunto, {PELO_NOME_DA_OPCAO}. {_LISTA_CORTADA}"
    )
    tamanho_pagina: TamanhoPagina = TAMANHO_PAGINA_PADRAO

    @field_validator(
        "relator", "orgao_julgador", "classe", "assunto", "jurisdicao", "comarca", mode="before", check_fields=False
    )
    @classmethod
    def _nome_aparado(cls, valor: object) -> object:
        # Em branco é o mesmo que sem o filtro; o download pede o nome com e sem
        # espaço nas pontas (``tjes.download._clausula_do_filtro``).
        return valor.strip() or None if isinstance(valor, str) else valor


class InputCJSGTJES(_InputFiltrosTJES, DataJulgamentoMixin, InstanciasMixin):
    """Filtros de :meth:`TJESScraper.cjsg`; ``segundo_grau`` e ``turmas_recursais`` são dos cores do PJe."""

    core: CoreCJSG = Field(
        default="pje2g",
        description="``pje2g`` traz os acórdãos e ``pje2g_mono``, as decisões monocráticas; ``legado`` e "
        "``turma_recursal_legado``, as bases antigas do Tribunal e da Turma Recursal. A data é ``data_juntada_*`` nos "
        "dois primeiros e ``data_julgamento_*`` nos legados. Outros filtros de cada core: "
        + _por_core(
            {core: tuple(f for f in _FILTROS_DO_CJSG if f in campos) for core, campos in CAMPOS_POR_CORE.items()}
        )
        + ".",
    )
    # So no 2o grau: o core ``pje1g`` do ``cjpg`` nao tem o campo, e o valor
    # vira busca no texto (17/12/2026).
    jurisdicao: Jurisdicao | None = Field(
        default=None,
        exclude=True,
        description="Deprecado, sai na 0.9.0: ``Tribunal de Justiça`` é ``turmas_recursais=False``, e ``Turma "
        "Recursal``, ``segundo_grau=False``.",
    )
    ordenacao: OrdenacaoCJSG | None = Field(
        default=None,
        description="Sem valor, por relevância. Por core, em ``asc`` ou ``desc``: "
        + _por_core(
            {core: tuple(dict.fromkeys(o.split()[0] for o in opcoes)) for core, opcoes in ORDENACOES_POR_CORE.items()}
        )
        + ".",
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
    def _data_do_core(self) -> Self:
        do_core = filtro_de_data(self.core)
        (do_outro,) = {"data_juntada", "data_julgamento"} - {do_core}
        if getattr(self, f"{do_outro}_inicio") or getattr(self, f"{do_outro}_fim"):
            raise ValueError(f"{do_outro}_* não vale no core {self.core!r}, em que o portal só filtra {do_core}_*.")
        return self

    @model_validator(mode="after")
    def _ler_jurisdicao(self) -> Self:
        if "jurisdicao_da_instancia" not in CAMPOS_POR_CORE[self.core]:
            self.recusar_junto_das_instancias(f"core={self.core!r}", "é a base antiga de uma instância só, sem")
        elif self.jurisdicao is not None:
            do_tribunal = self.jurisdicao == JURISDICAO_DA_INSTANCIA["segundo_grau"]
            self.ler_nome_antigo("jurisdicao", self.jurisdicao, "turmas_recursais" if do_tribunal else "segundo_grau")
            self.jurisdicao = None
        return self

    @property
    def jurisdicao_da_instancia(self) -> Jurisdicao | None:
        """O valor que a busca manda ao Solr; ``None`` busca nas duas."""
        return JURISDICAO_DA_INSTANCIA[self.instancias[0]] if len(self.instancias) == 1 else None

    @model_validator(mode="after")
    def _filtros_do_core(self) -> InputCJSGTJES:
        campos = CAMPOS_POR_CORE[self.core]
        # A ``jurisdicao`` que os cores do PJe têm já virou a instância.
        sem_campo = [f for f in (*_FILTROS_DO_CJSG, "jurisdicao") if getattr(self, f) and f not in campos]
        if sem_campo:
            raise ValueError(
                f"{', '.join(sem_campo)} nao existe(m) no core {self.core!r}: o valor viraria busca no texto. "
                f"Filtros do core: {', '.join(f for f in _FILTROS_DO_CJSG if f in campos)}."
            )
        return self


class _OutputCJSGTJESBase(OutputCJSGBase, OutputRelatoriaMixin):
    """Colunas comuns ao ``cjsg`` e ao ``cjpg`` do TJES."""

    classe: str | None = None
    classe_judicial_sigla: str | None = None
    assunto: str | None = None
    jurisdicao: str | None = None
    competencia: str | None = None
    dt_juntada: date | None = None
    data_hora_juntada: datetime | None = None
    id: str | int | None = None
    acordao: str | None = None
    inteiro_teor: str | None = None
    lista_assunto: str | None = None
    localizacao: str | None = None
    cargo_julgador: str | None = None


class OutputCJSGTJES(_OutputCJSGTJESBase, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJESScraper.cjsg`."""

    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None
    # Só no core ``turma_recursal_legado``: o ``legado`` não dá a hora.
    data_hora_julgamento: datetime | None = None
    # Só no core ``legado``: os números que a fonte junta ao CNJ com " | ".
    numero_antigo: str | None = None


class InputCJPGTJES(_InputFiltrosTJES):
    """Filtros de :meth:`TJESScraper.cjpg`; a data é a da juntada, a única que o portal filtra."""

    FILTRO_DE_DATA: ClassVar[str] = "data_juntada"

    # So no 1o grau: o core ``pje1g`` tem a comarca, e os de 2o grau, a ``jurisdicao``.
    comarca: str | None = Field(
        default=None, description=f"Como na coluna ``comarca`` (``Vitória``), {PELO_NOME_DA_OPCAO}."
    )
    # Opcoes do core ``pje1g`` (ver ORDENACOES_POR_CORE).
    ordenacao: OrdenacaoCJPG | None = Field(default=None, description="Sem valor, por relevância.")


class OutputCJPGTJES(OutputCJPGBase, _OutputCJSGTJESBase):
    """Colunas de :meth:`TJESScraper.cjpg`: as do ``cjsg`` mais ``comarca`` e o código dela, ``id_comarca``."""

    # O core ``pje1g`` não traz a data da sentença: ``data_julgamento`` sai vazia, e a data é a da juntada.
    comarca: str | None = None
