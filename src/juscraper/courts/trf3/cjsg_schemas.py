"""Schemas pydantic do ``cjsg`` do TRF3 (busca de jurisprudência).

Ficam fora de um ``schemas.py`` do tribunal porque a busca de jurisprudência
(``web.trf3.jus.br/jurisprudencia``) é um sistema separado da consulta
processual do PJe, com contrato e ciclo de mudança próprios.
"""
from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import AfterValidator, BeforeValidator, Field, model_validator

from ...common.avisos import avisar
from ...common.opcoes import PELO_NOME_DA_OPCAO, SEM_CONFERENCIA
from ...common.texto import chave_de_comparacao
from ...schemas import (
    CountOnlyMixin,
    InteiroPositivo,
    OutputCJSGBase,
    RetomadaMixin,
    SearchBase,
    UmaDataSoMixin,
)
from ...schemas.cjsg import (
    Instancia,
    InstanciasMixin,
    TipoDaDecisao,
    exigir_algum_criterio,
    informado,
    instancia_do_orgao,
)
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase
from ...schemas.mixins import OutputDataPublicacaoMixin, OutputRelatoriaMixin

BaseCJSGTRF3 = Literal[
    "acordaos",
    "turmas_recursais",
    "monocraticas",
    "monocraticas_turmas_recursais",
]
# As monocráticas do TRF3 e as das Turmas Recursais saem da mesma aba, pelas
# caixas "TRF3" e "Recursal (JEF)". Com as duas marcadas, ou nenhuma, o portal
# devolve só as do TRF3, e não a união; por isso cada origem é uma busca.

#: A base do portal de cada instância, para cada ``base`` do ``cjsg``.
BASE_DA_INSTANCIA: dict[BaseCJSGTRF3, dict[Instancia, BaseCJSGTRF3]] = {
    "acordaos": {"segundo_grau": "acordaos", "turma_recursal": "turmas_recursais"},
    "monocraticas": {"segundo_grau": "monocraticas", "turma_recursal": "monocraticas_turmas_recursais"},
}

#: Filtros que o formulário da aba "Monocráticas" não tem. O servidor ignoraria
#: o campo e devolveria resultado sem o filtro pedido.
FILTROS_SEM_MONOCRATICAS: tuple[str, ...] = ("orgao_julgador", "ementa", "indexacao")

#: Filtros que só o formulário da aba de acórdãos do TRF3 tem. Medido em
#: 15/11/2026, com "medicamento": nas Turmas Recursais, ``numclasse`` e
#: ``tema`` dão "Pesquisa Incorreta" e ``legislacao`` zera o resultado; nas
#: monocráticas, os três dão "Pesquisa Incorreta".
FILTROS_SO_ACORDAOS: tuple[str, ...] = ("numero_classe", "sistema_interamericano", "legislacao")

#: Filtros que, sozinhos, já contam como critério de pesquisa no formulário.
_CRITERIOS = (
    "numero_processo",
    "relator",
    "classe",
    "orgao_julgador",
    "ementa",
    "indexacao",
    *FILTROS_SO_ACORDAOS,
    "data_julgamento_inicio",
    "data_publicacao_inicio",
)


def _id_numerico_como_int(valor: object) -> object:
    """Texto só de dígitos é o ID da opção (``"2"`` vira ``2``), e não um trecho do nome do caso.

    Sem isso, a união ``int | str`` do pydantic guardaria ``"2"`` como texto,
    que nenhum nome de caso contém.
    """
    if isinstance(valor, str) and valor.strip().isdigit():
        return int(valor.strip())
    return valor


def _caso_com_letra_ou_numero(valor: object) -> object:
    """Recusa o trecho do nome do caso que não sobra nada em ASCII, como ``"☃"``.

    O download procura a :func:`~juscraper.common.texto.chave_de_comparacao`
    do trecho nas das opções do dropdown, cujos nomes têm espaço duplo
    (``"CORTE  IDH"``), acento e aspas e travessões tipográficos; o trecho
    de chave vazia não casa com nenhuma, e o schema o recusa antes de pedir
    o formulário. Texto só com espaços é filtro não informado.
    """
    if isinstance(valor, str) and informado(valor) and not chave_de_comparacao(valor):
        raise ValueError(
            f"TRF3 cjsg: o caso {valor!r} não tem letra nem número para buscar no "
            "dropdown \"Sistema Interamericano\". Passe o ID ou um trecho do nome."
        )
    return valor


# pylint: disable-next=too-many-ancestors  # filtros por mixins
class InputCJSGTRF3(SearchBase, InstanciasMixin, UmaDataSoMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TRF3Scraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    base: BaseCJSGTRF3 = Field(
        default="acordaos",
        description=(
            "``acordaos`` ou ``monocraticas``, do TRF3 e das Turmas Recursais dos JEFs. Deprecados, saem na 0.9.0: "
            "``turmas_recursais`` e ``monocraticas_turmas_recursais``, as mesmas duas com ``segundo_grau=False``."
        ),
    )
    numero_processo: str | None = Field(default=None, description="Com ou sem máscara.")
    relator: str | None = Field(
        default=None,
        description=(
            "Nome do relator ou do relator para o acórdão, como no formulário (``NERY JUNIOR``), "
            f"{SEM_CONFERENCIA}: o portal casa nomes parciais."
        ),
    )
    classe: str | None = Field(
        default=None,
        description=f"Classe como no formulário, com a sigla (``AI - AGRAVO DE INSTRUMENTO``), {SEM_CONFERENCIA}.",
    )
    orgao_julgador: str | None = Field(
        default=None,
        description=(
            f"Rótulo da opção (``3ª Turma``) ou nome indexado (``TERCEIRA TURMA``), {PELO_NOME_DA_OPCAO}; "
            "o valor da coluna ``orgao_julgador`` do resultado também serve. "
            "A busca manda o rótulo e o nome indexado, como o navegador, e traz os documentos gravados "
            "com qualquer dos dois. O nome diz a instância, e a busca só vai a ela. Rótulo de mais de uma opção "
            "(``5ª Turma`` nos acórdãos) levanta "
            "``ValueError``; texto que não casa com nenhuma opção vai como está. Não existe nas bases de monocráticas."
        ),
    )
    ementa: str | None = Field(
        default=None, description="Texto pesquisado só na ementa. Não existe nas bases de monocráticas.",
    )
    indexacao: str | None = Field(
        default=None,
        description=(
            "Texto pesquisado na indexação (\"Objeto do Processo\" nas Turmas Recursais). "
            "Não existe nas bases de monocráticas."
        ),
    )
    numero_classe: str | None = Field(
        default=None,
        description=(
            "Número do processo dentro da classe (``1708075`` em ``Ap - APELAÇÃO CÍVEL - 1708075``, "
            "nos acórdãos antigos). Só nos acórdãos do TRF3."
        ),
    )
    sistema_interamericano: Annotated[
        InteiroPositivo | str | None,
        BeforeValidator(_id_numerico_como_int, json_schema_input_type=InteiroPositivo | str | None),
        AfterValidator(_caso_com_letra_ou_numero),
        Field(
            description=(
                "Caso da Corte IDH no campo \"Sistema Interamericano\": o ID da opção (texto só de "
                "dígitos também vale) ou um trecho do nome (``Gomes Lund``), que tem de casar com uma "
                "só opção, senão ``ValueError`` com as opções. Nome sem letra nem dígito levanta "
                "``ValidationError`` antes de qualquer pedido. Só nos acórdãos do TRF3."
            ),
        ),
    ] = None
    legislacao: str | None = Field(
        default=None,
        description=(
            "Texto pesquisado nas referências legislativas (``LEI-8080``, "
            "``LEI PELÉ FED LEI 9615 1998``). Só nos acórdãos do TRF3."
        ),
    )
    # O maior do formulário, para mandar menos pedidos (25/12/2026: 1,1 s, com 2,7 MB).
    tamanho_pagina: Literal[10, 30, 50] = 50

    @model_validator(mode="after")
    def _ler_base_antiga(self) -> Self:
        for base, da_instancia in BASE_DA_INSTANCIA.items():
            if self.base == da_instancia["turma_recursal"]:
                self.ler_nome_antigo("base", self.base, "segundo_grau", junto=f" com base={base!r}")
                self.base = base
                break
        return self

    @model_validator(mode="after")
    def _instancia_que_tem_o_filtro(self) -> Self:
        """Deixa de fora a instância que não tem o filtro pedido, quando a busca seria nas duas."""
        if len(self.instancias) == 1 or self.base != "acordaos":
            return self
        if informado(self.orgao_julgador):
            # Cada órgão é de uma instância, e na aba da outra "3ª Turma" acharia a 3ª Turma Recursal.
            self.segundo_grau = instancia_do_orgao(self.orgao_julgador) == "segundo_grau"
            self.turmas_recursais = not self.segundo_grau
        elif so_do_trf3 := [nome for nome in FILTROS_SO_ACORDAOS if informado(getattr(self, nome))]:
            avisar(
                f"TRF3: as Turmas Recursais não têm o filtro {', '.join(so_do_trf3)}, e a busca as deixa de fora. Para "
                "buscar sem este aviso, passe turmas_recursais=False."
            )
            self.turmas_recursais = False
        return self

    @property
    def base_do_portal(self) -> BaseCJSGTRF3:
        """A base do portal da busca de uma instância só; com as duas ligadas, a do TRF3."""
        return BASE_DA_INSTANCIA[self.base][self.instancias[0]]

    @property
    def por_instancia(self) -> dict[str, Self]:
        """A mesma pesquisa em cada instância ligada: o portal tem uma aba para cada."""
        return {
            instancia: self.model_copy(
                update={"segundo_grau": instancia == "segundo_grau", "turmas_recursais": instancia == "turma_recursal"}
            )
            for instancia in self.instancias
        }

    @model_validator(mode="after")
    def _combinacoes_do_formulario(self) -> InputCJSGTRF3:
        """Recusa combinações que o formulário do portal não consegue expressar.

        Filtro de texto só com espaços conta como não informado
        (:func:`~juscraper.schemas.cjsg.informado`: ``build_cjsg_payload`` apara
        relator, classe e órgão, e ``"   "`` chega ao portal como campo vazio),
        tanto na recusa de filtro que a base não tem quanto na exigência de critério.

        Raises:
            ValueError: Filtro que o formulário da base não tem; nenhum
                critério de pesquisa. As datas de julgamento e de publicação
                juntas, :class:`~juscraper.schemas.UmaDataSoMixin` recusa.
        """
        if self.base == "monocraticas":
            quais, ausentes = "monocráticas", FILTROS_SEM_MONOCRATICAS + FILTROS_SO_ACORDAOS
        else:
            quais, ausentes = "Turmas Recursais", FILTROS_SO_ACORDAOS if self.turmas_recursais else ()
        if recusados := [nome for nome in ausentes if informado(getattr(self, nome))]:
            raise ValueError(
                f"TRF3 cjsg: a busca das {quais} não aceita o(s) filtro(s) {', '.join(recusados)}; o formulário dela "
                "não tem esses campos."
            )
        exigir_algum_criterio(
            "TRF3 cjsg",
            "Sem critério, o portal recusa a busca.",
            pesquisa=self.pesquisa,
            **{nome: getattr(self, nome) for nome in _CRITERIOS},
        )
        return self


class OutputCJSGTRF3(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TRF3Scraper.cjsg`."""

    classe: str | None = None
    relator_acordao: str | None = None
    meio_publicacao: str | None = None
    decisao: str | None = None
    inteiro_teor: str | None = None
    url_inteiro_teor: str | None = None
    base: str | None = None
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None


class InputBaixarAcordaosTRF3(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TRF3Scraper.baixar_acordaos`."""


class OutputBaixarAcordaosTRF3(OutputBaixarAcordaosBase, OutputCJSGTRF3):
    """Colunas de :meth:`TRF3Scraper.baixar_acordaos`: as do :class:`OutputCJSGTRF3`, o arquivo e o motivo."""
