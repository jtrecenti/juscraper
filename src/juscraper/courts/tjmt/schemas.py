"""Schemas Pydantic dos endpoints do scraper do TJMT.

Integrado em :mod:`juscraper.courts.tjmt.client` desde o lote L2 do #165 —
:meth:`TJMTScraper.cjsg_download` valida kwargs via :class:`InputCJSGTJMT`
com ``extra="forbid"`` herdado de :class:`SearchBase`.
"""
from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import Field, ValidationInfo, field_validator

from ...schemas import (
    AutoChunkMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
    TamanhoPagina,
)
from ...utils.texto import sem_acento

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJMTScraper``.
TipoConsulta = Literal["Acordao", "DecisaoMonocratica"]
TipoProcesso = Literal["Criminal", "Civel", "Cível"]

# A API devolve no máximo os 10.000 primeiros resultados de uma consulta.
# Medido em 04/11/2026: quando indicePagina * quantidadePagina +
# quantidadePagina passa de 10.000, a resposta é HTTP 500 com corpo vazio
# (com 10 por página, o índice 999 responde e o 1000 falha; com 100, o 99
# responde e o 100 falha).
MAX_RESULTS = 10_000

#: Código da API de cada ``tipo_processo`` aceito.
CODIGOS_TIPO_PROCESSO: dict[TipoProcesso, str] = {"Criminal": "1", "Civel": "2", "Cível": "2"}


def normalizar_nome(valor: str) -> str:
    """O nome de relator, órgão julgador ou classe como a API o casa.

    Junta os espaços, tira os acentos e passa a maiúsculas. Com
    :func:`~juscraper.utils.texto.sem_acento`, e não ``para_ascii``: os nomes
    da API mantêm "ª" e "º" ("2ª CAMARA").
    """
    return sem_acento(" ".join(valor.strip().split())).upper()


def _recusar_identificador(valor: str, nome: str) -> None:
    """Recusa o nome só com dígitos: a API casa o nome, não o identificador."""
    if normalizar_nome(valor).isdigit():
        raise ValueError(f"{nome} não aceita identificadores numéricos.")


class InputCJSGTJMT(SearchBase, DataPublicacaoMixin, AutoChunkMixin, RetomadaMixin):
    """Entradas aceitas por ``cjsg`` e ``cjsg_download`` do TJMT.

    Endpoint REST JSON de produção.

    A API filtra datas só por publicação (``periodoDataDe``/``periodoDataAte``),
    e o fim do intervalo é inclusivo. Ela não filtra por data de julgamento,
    então o modelo não declara ``data_julgamento_*``: passá-los levanta
    ``TypeError`` por ``extra="forbid"``, antes de qualquer requisição.

    ``relator``, ``orgao_julgador`` e ``classe`` recebem o nome, não o
    identificador numérico; o downloader tira acentos, junta espaços e passa a
    maiúsculas, e a API só casa o nome exato. ``classe`` vai como
    ``fqTipoProcesso``, a faceta de classe do portal (#493), e aceita também
    uma lista de nomes, que a API soma. O modelo recusa nome só com dígitos,
    nome com vírgula (salvo o de dentro da lista de classes) e item vazio na
    lista de classes. ``tipo_processo`` aceita ``"Criminal"``, ``"Civel"``
    ou ``"Cível"``, e ``tamanho_pagina`` vai até :data:`MAX_RESULTS`.

    ``auto_chunk`` (de :class:`AutoChunkMixin`) divide por data de publicação
    a busca acima do teto de 10.000 resultados.

    ``BACKEND_DATE_FORMAT="%Y-%m-%d"`` (ISO) — o Hellsgate aceita datas em
    ``YYYY-MM-DD``, entao :func:`apply_input_pipeline_search` coage as
    datas para esse formato antes de validar (refs #173).
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    tipo_consulta: TipoConsulta = "Acordao"
    relator: str | None = None
    orgao_julgador: str | None = None
    tipo_processo: TipoProcesso | None = None
    classe: Annotated[str | list[str] | None, SemItemVazio] = None
    thesaurus: bool = False
    tamanho_pagina: Annotated[TamanhoPagina, Field(le=MAX_RESULTS)] = 10

    @field_validator("relator", "orgao_julgador")
    @classmethod
    def _nome_unico(cls, valor: str | None, info: ValidationInfo) -> str | None:
        """Recusa nome com vírgula ou só com dígitos.

        Medido em 16/11/2026: a API parte ``fqRelator`` e ``fqOrgaoJulgador``
        na vírgula e soma os resultados de cada parte (dois relatores com 1 e
        152 resultados devolveram 153). Nenhum nome das facetas tem vírgula,
        então ela só pode vir de um engano, que filtraria por outros nomes.
        """
        if valor is None:
            return None
        nome = str(info.field_name)
        if "," in valor:
            raise ValueError(
                f"{nome} não aceita vírgula: a API do TJMT a lê como separador de nomes "
                "e somaria os resultados de cada parte. Informe um nome por consulta."
            )
        _recusar_identificador(valor, nome)
        return valor

    @field_validator("classe")
    @classmethod
    def _classes(cls, valor: str | list[str] | None) -> str | list[str] | None:
        """Recusa classe em texto com vírgula e nome só com dígitos.

        Medido em 16/11/2026: a API parte ``fqTipoProcesso`` na vírgula e
        soma as classes. Numa string, a vírgula tanto pode ser do nome quanto
        de uma lista escrita como texto, que devolveria busca vazia; por isso
        só a lista aceita nome com vírgula. O texto em branco e o item vazio da
        lista, :data:`SemItemVazio` já tratou.
        """
        if isinstance(valor, str):
            if "," in valor:
                raise ValueError(
                    "classe em texto não aceita vírgula. Para várias classes, passe uma lista "
                    '(classe=["Apelação Cível", "Agravo de Instrumento"]); para uma classe com vírgula '
                    "no nome, passe-a dentro de uma lista."
                )
            _recusar_identificador(valor, "classe")
        elif valor is not None:
            for nome in valor:
                _recusar_identificador(nome, "classe")
        return valor

    @field_validator("tipo_processo", mode="before")
    @classmethod
    def _tipo_processo_vazio(cls, valor: object) -> object:
        """``""`` não filtra, como ``None``; os demais valores vão ao ``Literal``."""
        return None if valor == "" else valor


class OutputCJSGTJMT(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJMTScraper.cjsg`.

    Reflete ``tjmt.parse.cjsg_parse``. ``numero_unico`` (formato antigo)
    ja foi renomeado para ``processo`` no parser.

    ``id`` é o ``idDocumento`` da API, que vem ``0`` em decisões
    monocráticas antigas (``origem="Proteus"``): nelas, não serve de chave.
    ``uuid`` é o campo ``id`` da API, distinto em cada documento; use-o
    para deduplicar (#490).

    ``data_julgamento`` e ``data_publicacao`` vêm vazias quando a API não
    tem a data: ela a grava como 01/01/0001 (``tjmt.parse.DATA_AUSENTE``),
    como na publicação das decisões monocráticas sem data, que sai como a
    célula sem data.
    """

    id: int | str | None = None
    tipo: str | None = None
    observacao: str | None = None
    classe: str | None = None
    assunto: str | None = None
    tipo_acao: str | None = None
    tipo_processo: str | None = None
    redator_designado: str | None = None
    sigla_classe_feito: str | None = None
    instancia: str | None = None
    origem: str | None = None
    julgamento: str | None = None
    uuid: str | None = None
