"""Pydantic schemas for TJPA scraper endpoints."""
from __future__ import annotations

import unicodedata
from datetime import date
from typing import Annotated, ClassVar, Literal

from pydantic import ValidationInfo, field_validator, model_validator

from ...core.avisos import avisar
from ...schemas import (
    AutoChunkMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
)
from ...utils.params import ler_data_usuario
from ...utils.texto import chave_de_comparacao
from .exceptions import FiltroDeDataIncompletoWarning

# Valores aceitos em ``sort_by``.
SortBy = Literal["datajulgamento", "datapublicacao", "relevancia"]

#: Valores de ``tipo`` e de ``origem`` no catálogo do portal (``GET /bff/api/decisoes/filtros``,
#: 18/12/2026). O portal ignora maiúsculas, mas não acentos: sem acento, devolve 0 resultados sem erro.
MONOCRATICA = "decisão monocrática"
TIPOS = ("acórdão", MONOCRATICA)
ORIGENS = ("tribunal de justiça do estado do pará", "turmas recursais dos juizados especiais")


def _valores_do_catalogo(campo: str, valores: list | None, catalogo: tuple[str, ...]) -> list | None:
    """Os ``valores`` como o catálogo os escreve; o portal ignora maiúsculas.

    Raises:
        ValueError: Quando um valor não está no catálogo, também quando só lhe
            falta o acento: o portal devolveria 0 resultados sem erro.
    """
    if valores is None:
        return None
    por_chave = {chave_de_comparacao(item): item for item in catalogo}
    saida = []
    for valor in map(str, valores):
        if (item := " ".join(unicodedata.normalize("NFC", valor).lower().split())) in catalogo:
            saida.append(item)
            continue
        com_acento = por_chave.get(chave_de_comparacao(valor))
        dica = f' O portal só reconhece o valor com acento: "{com_acento}".' if com_acento else ""
        aceitos = ", ".join(f'"{aceito}"' for aceito in catalogo)
        raise ValueError(
            f"{campo}={valor!r} não é um valor do portal do TJPA, que devolve 0 resultados sem erro para ele.{dica} "
            f"Valores aceitos: {aceitos}."
        )
    return saida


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
    """Accepted input for TJPA ``cjsg`` / ``cjsg_download``.

    Wired em :meth:`juscraper.courts.tjpa.client.TJPAScraper.cjsg_download`
    desde o #183 (eliminada duplicacao do pipeline em ``cjsg``) — kwargs
    desconhecidos viram :class:`TypeError` em ambos ``cjsg`` e
    ``cjsg_download``. ``cjsg`` e wrapper trivial (``download → parse``).

    Endpoint REST JSON (BFF). Filtros de data herdados dos mixins. Backend espera ``YYYY-MM-DD``.
    ``auto_chunk`` (de :class:`AutoChunkMixin`) divide por data de julgamento
    a busca cuja contagem chega ao teto de 10.000 resultados.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    relator: str | None = None
    orgao_julgador_colegiado: str | None = None
    classe: str | None = None
    assunto: str | None = None
    # Valores de ``ORIGENS`` e ``TIPOS``; ver ``_valores_do_catalogo``.
    origem: Annotated[list | None, SemItemVazio] = None
    tipo: Annotated[list | None, SemItemVazio] = None
    sort_order: Literal["asc", "desc"] = "desc"
    sort_by: SortBy = "datajulgamento"

    @field_validator("origem", "tipo")
    @classmethod
    def _valores_do_portal(cls, valor: list | None, info: ValidationInfo) -> list | None:
        catalogo = ORIGENS if info.field_name == "origem" else TIPOS
        return _valores_do_catalogo(str(info.field_name), valor, catalogo)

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
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJPAScraper.cjsg`.

    Reflete ``tjpa.parse.cjsg_parse_manager``. ``assunto`` vem como string
    com multiplas entradas separadas por ``"; "`` (parser concatena dicts).

    ``data_julgamento`` e ``data_publicacao`` vêm vazias (``NaT``) quando o
    índice não tem a data: ele a grava como 01/01/1970 ou ``null``, e as duas
    formas saem iguais (``tjpa.parse.DATA_AUSENTE``). Em 18/12/2026, quase
    todas as decisões monocráticas julgadas desde 2022 estavam assim no
    julgamento, e a maior parte das decisões, na publicação. ``data_documento``
    passa como vem: nas 1.000 decisões de 01/01/1970 sondadas, nunca veio em 1970.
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
