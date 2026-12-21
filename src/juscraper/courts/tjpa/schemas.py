"""Schemas do ``cjsg`` do TJPA."""
from __future__ import annotations

from datetime import date
from typing import ClassVar, Literal

from pydantic import Field, ValidationInfo, field_validator, model_validator

from ...core.avisos import avisar
from ...schemas import (
    AutoChunkMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NomeOuLista,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...utils.opcoes import Opcao, Opcoes
from ...utils.params import ler_data_usuario
from .exceptions import FiltroDeDataIncompletoWarning

# Valores aceitos em ``sort_by``.
SortBy = Literal["datajulgamento", "datapublicacao", "relevancia"]

#: Valores de ``tipo`` e de ``origem`` no catálogo do portal (``GET /bff/api/decisoes/filtros``,
#: 18/12/2026). O portal ignora maiúsculas, mas não acentos: sem acento, devolve 0 resultados sem erro.
MONOCRATICA = "decisão monocrática"
TIPOS = ("acórdão", MONOCRATICA)
ORIGENS = ("tribunal de justiça do estado do pará", "turmas recursais dos juizados especiais")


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


class InputCJSGTJPA(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros do ``cjsg`` do TJPA.

    Com ``data_julgamento_*`` e decisões monocráticas no ``tipo``, ou com
    ``data_publicacao_*``, emite ``FiltroDeDataIncompletoWarning``; só
    monocráticas com ``data_julgamento_inicio`` de 2023 em diante levanta
    ``ValidationError``, porque a busca volta vazia.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    relator: str | None = None
    orgao_julgador_colegiado: str | None = None
    classe: str | None = None
    assunto: str | None = None
    # Valores de ``ORIGENS`` e ``TIPOS``; ver ``CATALOGOS``.
    origem: NomeOuLista = Field(
        default=None,
        description="``tribunal de justiça do estado do pará`` (sem valor, só ela) e ``turmas recursais dos "
        "juizados especiais``, ou lista delas. Acento, caixa e espaços não importam; o valor fora da lista "
        "levanta ``ValidationError``.",
    )
    tipo: NomeOuLista = Field(
        default=None,
        description="``acórdão`` e ``decisão monocrática`` (sem valor, os dois), ou lista deles, com a regra "
        "de ``origem``.",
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
    """Colunas de :meth:`TJPAScraper.cjsg`; ``assunto`` junta os assuntos com ``"; "``.

    ``data_julgamento`` e ``data_publicacao`` vêm vazias (``NaT``) quando o
    índice não tem a data, que ele grava como 01/01/1970 ou ``null``
    (``tjpa.parse.DATA_AUSENTE``). ``data_documento`` passa como vem.
    """

    id: int | str | None = None
    tipo: str | None = None
    area: str | None = None
    origem: str | None = None
    classe: str | None = None
    id_classe: str | int | None = None
    assunto: str | None = None
    id_assunto: str | int | None = None
    orgao_julgador_colegiado: str | None = None
    competencia: str | None = None
    data_documento: date | str | None = None
    sentido_decisao: str | None = None
    especie: str | None = None
    sistema_origem: str | None = None
    hash_storage: str | None = None
