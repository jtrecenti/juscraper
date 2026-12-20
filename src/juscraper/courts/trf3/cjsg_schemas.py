"""Schemas pydantic do ``cjsg`` do TRF3 (busca de jurisprudência).

Ficam fora de um ``schemas.py`` do tribunal porque a busca de jurisprudência
(``web.trf3.jus.br/jurisprudencia``) é um sistema separado da consulta
processual do PJe, com contrato e ciclo de mudança próprios.
"""
from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import AfterValidator, BeforeValidator, Field, model_validator

from ...schemas import (
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    InteiroSemBool,
    OutputCJSGBase,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.mixins import OutputDataPublicacaoMixin, OutputRelatoriaMixin
from ...utils.params import exigir_algum_criterio, informado
from ...utils.texto import chave_de_comparacao

BaseCJSGTRF3 = Literal[
    "acordaos",
    "turmas_recursais",
    "monocraticas",
    "monocraticas_turmas_recursais",
]
# As monocráticas do TRF3 e as das Turmas Recursais saem da mesma aba, pelas
# caixas "TRF3" e "Recursal (JEF)". Com as duas marcadas, ou nenhuma, o portal
# devolve só as do TRF3, e não a união; por isso cada origem é uma base.

#: Filtros que o formulário da aba "Monocráticas" não tem. O servidor ignoraria
#: o campo e devolveria resultado sem o filtro pedido.
FILTROS_SEM_MONOCRATICAS: tuple[str, ...] = ("orgao_julgador", "ementa", "indexacao")

#: Filtros que só o formulário da aba de acórdãos do TRF3 tem. Medido em
#: 15/11/2026, com "medicamento": nas Turmas Recursais, ``numclasse`` e
#: ``tema`` dão "Pesquisa Incorreta" e ``legislacao`` zera o resultado; nas
#: monocráticas, os três dão "Pesquisa Incorreta".
FILTROS_SO_ACORDAOS: tuple[str, ...] = ("numero_classe", "sistema_interamericano", "legislacao")

#: Filtros que o formulário de cada base não tem, recusados por
#: :class:`InputCJSGTRF3`.
_FILTROS_AUSENTES: dict[str, tuple[str, ...]] = {
    "acordaos": (),
    "turmas_recursais": FILTROS_SO_ACORDAOS,
    "monocraticas": FILTROS_SEM_MONOCRATICAS + FILTROS_SO_ACORDAOS,
    "monocraticas_turmas_recursais": FILTROS_SEM_MONOCRATICAS + FILTROS_SO_ACORDAOS,
}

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

    O download procura a :func:`~juscraper.utils.texto.chave_de_comparacao`
    do trecho nas das opções do dropdown, cujos nomes têm espaço duplo
    (``"CORTE  IDH"``), acento e aspas e travessões tipográficos; a chave
    vazia estaria em toda opção e escolheria uma sem casar nada. Texto só
    com espaços é filtro não informado.
    """
    if isinstance(valor, str) and informado(valor) and not chave_de_comparacao(valor):
        raise ValueError(
            f"TRF3 cjsg: o caso {valor!r} não tem letra nem número para buscar no "
            "dropdown \"Sistema Interamericano\". Passe o ID ou um trecho do nome."
        )
    return valor


class InputCJSGTRF3(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Entrada aceita por :meth:`TRF3Scraper.cjsg` e ``cjsg_download``.

    O formulário tem um só par de datas, de julgamento ou de publicação, e
    cada base tem seus campos; o ``model_validator`` recusa o que o
    formulário não expressa e a busca sem nenhum critério.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    base: BaseCJSGTRF3 = Field(
        default="acordaos",
        description=(
            "``acordaos`` (acórdãos do TRF3), ``turmas_recursais`` (acórdãos das Turmas Recursais dos "
            "JEFs), ``monocraticas`` (decisões monocráticas do TRF3) ou ``monocraticas_turmas_recursais`` "
            "(decisões monocráticas das Turmas Recursais). Uma base por busca."
        ),
    )
    numero_processo: str | None = Field(default=None, description="Com ou sem máscara.")
    relator: str | None = Field(
        default=None,
        description=(
            "Nome do relator ou do relator para o acórdão, como no formulário (``NERY JUNIOR``); "
            "o portal casa nomes parciais."
        ),
    )
    classe: str | None = Field(
        default=None, description="Classe como no formulário, com a sigla (``AI - AGRAVO DE INSTRUMENTO``).",
    )
    orgao_julgador: str | None = Field(
        default=None,
        description=(
            "Rótulo da opção (``3ª Turma``) ou nome indexado (``TERCEIRA TURMA``), sem diferença de "
            "acento, caixa e espaços; o valor da coluna ``orgao_julgador`` do resultado também serve. "
            "A busca manda o rótulo e o nome indexado, como o navegador, e traz os documentos gravados "
            "com qualquer dos dois. Rótulo de mais de uma opção (``5ª Turma`` nos acórdãos) levanta "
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
            "nos acórdãos antigos). Só na base ``acordaos``."
        ),
    )
    sistema_interamericano: Annotated[
        Annotated[InteiroSemBool, Field(ge=1)] | str | None,
        BeforeValidator(_id_numerico_como_int, json_schema_input_type=int | str | None),
        AfterValidator(_caso_com_letra_ou_numero),
        Field(
            description=(
                "Caso da Corte IDH no campo \"Sistema Interamericano\": o ID da opção (texto só de "
                "dígitos também vale) ou um trecho do nome (``Gomes Lund``), que tem de casar com uma "
                "só opção, senão ``ValueError`` com as opções. Nome sem letra nem dígito levanta "
                "``ValidationError`` antes de qualquer pedido. Só na base ``acordaos``."
            ),
        ),
    ] = None
    legislacao: str | None = Field(
        default=None,
        description=(
            "Texto pesquisado nas referências legislativas (``LEI-8080``, "
            "``LEI PELÉ FED LEI 9615 1998``). Só na base ``acordaos``."
        ),
    )
    tamanho_pagina: Literal[10, 30, 50] = 10

    @model_validator(mode="after")
    def _combinacoes_do_formulario(self) -> InputCJSGTRF3:
        """Recusa combinações que o formulário do portal não consegue expressar.

        Filtro de texto só com espaços conta como não informado
        (:func:`~juscraper.utils.params.informado`: ``build_cjsg_payload`` apara
        relator, classe e órgão, e ``"   "`` chega ao portal como campo vazio),
        tanto na recusa de filtro que a base não tem quanto na exigência de critério.

        Raises:
            ValueError: Datas de julgamento e de publicação juntas; filtro que o
                formulário da base não tem; nenhum critério de pesquisa.
        """
        tem_julgamento = bool(self.data_julgamento_inicio or self.data_julgamento_fim)
        tem_publicacao = bool(self.data_publicacao_inicio or self.data_publicacao_fim)
        if tem_julgamento and tem_publicacao:
            raise ValueError(
                "TRF3 cjsg: o formulário filtra por um só tipo de data. Passe "
                "data_julgamento_* ou data_publicacao_*, não os dois."
            )
        recusados = [nome for nome in _FILTROS_AUSENTES[self.base] if informado(getattr(self, nome))]
        if recusados:
            raise ValueError(
                f"TRF3 cjsg: a base {self.base!r} não aceita o(s) filtro(s) "
                f"{', '.join(recusados)}; o formulário dessa base não tem esses campos."
            )
        exigir_algum_criterio(
            "TRF3 cjsg",
            "Sem critério, o portal recusa a busca.",
            pesquisa=self.pesquisa,
            **{nome: getattr(self, nome) for nome in _CRITERIOS},
        )
        return self


class OutputCJSGTRF3(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas observáveis em uma linha do DataFrame de :meth:`TRF3Scraper.cjsg`.

    Reflete ``trf3.cjsg_parse.cjsg_parse_manager``. Nas bases de monocráticas,
    ``ementa`` traz o texto da decisão (decisão monocrática não tem ementa) e
    ``orgao_julgador`` vem vazio. ``url_inteiro_teor`` só existe em acórdãos
    (TRF3 e Turmas Recursais).
    """

    classe: str | None = None
    relator_acordao: str | None = None
    meio_publicacao: str | None = None
    inteiro_teor: str | None = None
    url_inteiro_teor: str | None = None
    base: str | None = None
