"""Schemas do ``cjsg`` do TJPA."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import ClassVar, Literal, Self

from pydantic import Field, ValidationInfo, field_validator, model_validator

from ...common.avisos import avisar
from ...common.datas import ler_data_usuario
from ...common.opcoes import PELO_NOME_DA_OPCAO, SEM_CONFERENCIA, Opcao, Opcoes
from ...schemas import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NomeOuLista,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia, InstanciasMixin, TipoDaDecisao
from .exceptions import FiltroDeDataIncompletoWarning

# Valores aceitos em ``sort_by``.
SortBy = Literal["datajulgamento", "datapublicacao", "relevancia"]

#: Valores de ``tipo`` e de ``origem`` no catálogo do portal (``GET /bff/api/decisoes/filtros``,
#: 18/12/2026). O portal ignora maiúsculas, mas não acentos: sem acento, devolve 0 resultados sem erro.
MONOCRATICA = "decisão monocrática"
TIPOS = ("acórdão", MONOCRATICA)
ORIGEM_DA_INSTANCIA: Mapping[Instancia, str] = {
    "segundo_grau": "tribunal de justiça do estado do pará",
    "turma_recursal": "turmas recursais dos juizados especiais",
}
ORIGENS = tuple(ORIGEM_DA_INSTANCIA.values())


def _catalogo(campo: str, valores: tuple[str, ...]) -> Opcoes[str]:
    """Os valores de ``campo`` no catálogo do portal, cada um como o catálogo o escreve."""
    return Opcoes(
        [Opcao(valor, valor) for valor in valores],
        rotulo="TJPA cjsg",
        filtro=campo,
        onde="no catálogo do portal",
        dica="O portal devolve 0 resultados, sem erro, para valor fora dele.",
    )


#: ``tipo`` e ``origem`` pelo catálogo: o valor casa sem diferença de acento, caixa e espaços, e vai
#: ao portal como o catálogo o escreve (o portal ignora maiúsculas, mas não acentos).
CATALOGOS = {"origem": _catalogo("origem", ORIGENS), "tipo": _catalogo("tipo", TIPOS)}


#: Desde quando nenhuma decisão monocrática tem data de julgamento no índice:
#: em 18/12/2026, a busca só delas, com o filtro de julgamento a partir de
#: 2023, voltava vazia nas duas origens (com e sem termo).
MONOCRATICAS_SEM_DATA_DE_JULGAMENTO = date(2023, 1, 1)
#: Como alcançar as decisões monocráticas por data, dito nos avisos de ``_avisa_dos_filtros_de_data``.
_COMO_BUSCAR_MONOCRATICAS = (
    "Nas decisões monocráticas, a data está na coluna data_documento, que o portal não filtra: para tê-las, "
    "busque sem o filtro de data e filtre essa coluna."
)


class InputCJSGTJPA(  # pylint: disable=too-many-ancestors  # filtros por mixins
    SearchBase, InstanciasMixin, DataJulgamentoMixin, DataPublicacaoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin
):
    """Filtros de :meth:`TJPAScraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    # O download leva relator, órgão e classe ao valor do catálogo (``download.conferir_filtros_no_catalogo``).
    relator: str | None = Field(
        default=None,
        description=f"Um relator do catálogo de filtros do portal, {PELO_NOME_DA_OPCAO}.",
    )
    orgao_julgador_colegiado: str | None = Field(
        default=None,
        description=f"Um órgão julgador colegiado do catálogo de filtros do portal, {PELO_NOME_DA_OPCAO}.",
    )
    classe: str | None = Field(
        default=None,
        description=f"Uma classe do catálogo de filtros do portal, como ``apelação cível``, {PELO_NOME_DA_OPCAO}.",
    )
    assunto: str | None = Field(
        default=None,
        description="Um assunto, com os acentos e os espaços como o portal os escreve; maiúsculas não contam. Vai "
        f"como foi escrito, {SEM_CONFERENCIA}: o catálogo do portal traz só os 250 "
        "primeiros assuntos em ordem alfabética, e o portal filtra "
        "também pelos que ficam fora dele (``indenização por dano moral``).",
    )
    # Valores de ``ORIGENS`` e ``TIPOS``; ver ``CATALOGOS``.
    origem: NomeOuLista = Field(
        default=None,
        exclude=True,
        description=f"Deprecado, sai na 0.9.0: ``{ORIGENS[0]}`` é ``turmas_recursais=False``, e ``{ORIGENS[1]}``, "
        "``segundo_grau=False``.",
    )
    tipo: NomeOuLista = Field(
        default=None,
        description=f"``{TIPOS[0]}`` ou ``{TIPOS[1]}`` (sem valor, os dois), {PELO_NOME_DA_OPCAO}.",
    )
    sort_order: Literal["asc", "desc"] = "desc"
    sort_by: SortBy = Field(
        default="datajulgamento",
        description="O índice tem datas de julgamento impossíveis, como o ano 8201, que vêm primeiro "
        "em ``datajulgamento`` decrescente; ``data_julgamento_fim`` as exclui.",
    )

    @field_validator("origem", "tipo")
    @classmethod
    def _valores_do_portal(cls, valor: list[str] | None, info: ValidationInfo) -> list[str] | None:
        return None if valor is None else CATALOGOS[str(info.field_name)].valores(valor)

    @model_validator(mode="after")
    def _ler_origem(self) -> Self:
        if self.origem is not None:
            campos = zip(("segundo_grau", "turmas_recursais"), ORIGENS, strict=True)
            fora = [campo for campo, origem in campos if origem not in self.origem]
            self.ler_nome_antigo("origem", self.origem, fora[0] if len(fora) == 1 else None)
        return self

    @property
    def origens(self) -> list[str]:
        """Os valores de ``origem`` das instâncias ligadas, como o portal os recebe."""
        return [ORIGEM_DA_INSTANCIA[instancia] for instancia in self.instancias]

    @model_validator(mode="after")
    def _avisa_dos_filtros_de_data(self) -> InputCJSGTJPA:
        """Avisa quando o filtro de data deixa de fora decisões que o índice guarda sem a data.

        O índice grava a data ausente como 01/01/1970 (18/12/2026): as decisões
        monocráticas julgadas desde 2022 não têm data de julgamento, e a maior
        parte das decisões não tem data de publicação. A data que elas trazem
        é a ``data_documento``, que o portal não filtra.

        Raises:
            ValueError: Quando o ``tipo`` pede só decisões monocráticas e
                ``data_julgamento_inicio`` é de :data:`MONOCRATICAS_SEM_DATA_DE_JULGAMENTO`
                em diante: a busca volta vazia.

        Avisos:
            ``FiltroDeDataIncompletoWarning``: Com ``data_julgamento_*`` e
            decisões monocráticas no ``tipo``, ou com ``data_publicacao_*``.
        """
        tipos = set(self.tipo or TIPOS)  # sem ``tipo`` (ou com a lista vazia), o portal busca os dois
        com_monocraticas = MONOCRATICA in tipos
        so_monocraticas = tipos == {MONOCRATICA}
        inicio = ler_data_usuario(self.data_julgamento_inicio)
        if so_monocraticas and inicio is not None and inicio >= MONOCRATICAS_SEM_DATA_DE_JULGAMENTO:
            raise ValueError(
                "TJPA: no índice do portal, as decisões monocráticas julgadas desde 2022 não têm data de julgamento "
                "(vêm com 01/01/1970 ou sem data), e a busca só delas com data_julgamento_inicio a partir de "
                f"{MONOCRATICAS_SEM_DATA_DE_JULGAMENTO:%d/%m/%Y} volta vazia. {_COMO_BUSCAR_MONOCRATICAS}"
            )
        if com_monocraticas and (self.data_julgamento_inicio or self.data_julgamento_fim):
            avisar(
                "TJPA: o filtro de data de julgamento deixa de fora as decisões monocráticas que o índice do portal "
                "guarda com a data 01/01/1970 ou sem data, que são quase todas as julgadas desde 2022 e a maior "
                f"parte das turmas recursais. Os acórdãos têm a data. {_COMO_BUSCAR_MONOCRATICAS}",
                FiltroDeDataIncompletoWarning,
            )
        if self.data_publicacao_inicio or self.data_publicacao_fim:
            avisar(
                "TJPA: o filtro de data de publicação deixa de fora as decisões que o índice do portal guarda com a "
                "data 01/01/1970 ou sem data, que são a maior parte: nos acórdãos, só parte dos publicados em 2026 "
                "tem a data, e nas decisões monocráticas, só parte das publicadas desde meados de 2025. Para os "
                f"acórdãos, use data_julgamento_*. {_COMO_BUSCAR_MONOCRATICAS}",
                FiltroDeDataIncompletoWarning,
            )
        return self


class OutputCJSGTJPA(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJPAScraper.cjsg`."""

    id: int | str | None = None
    tipo: str | None = None
    area: str | None = None
    origem: str | None = None
    # Pela ``origem`` da linha.
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None
    classe: str | None = None
    id_classe: str | int | None = None
    assunto: str | None = None
    id_assunto: str | int | None = None
    orgao_julgador_colegiado: str | None = None
    competencia: str | None = None
    data_documento: date | None = None
    sentido_decisao: str | None = None
    especie: str | None = None
    sistema_origem: str | None = None
    hash_storage: str | None = None
