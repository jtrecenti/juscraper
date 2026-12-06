"""Schemas pydantic do raspador do STM."""
from __future__ import annotations

from datetime import date
from typing import ClassVar, Literal

import pandas as pd
from pydantic import ConfigDict

from ...schemas import OutputCJSGBase, SearchBase
from ...schemas.mixins import DataJulgamentoMixin, DataPublicacaoMixin, OutputDataPublicacaoMixin, RetomadaMixin


class InputCJSGSTM(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros aceitos por ``STMScraper.cjsg`` / ``cjsg_download``.

    ``buscar_em`` é o seletor da caixa de busca do portal. Os demais filtros são
    os da coluna "Filtrar por" e casam com o valor exato que o portal exibe,
    em maiúsculas (``"APELAÇÃO"``, ``"CARLOS VUYK DE AQUINO"``).

    O portal filtra datas por intervalo só na pesquisa avançada. Com
    ``data_julgamento_*`` ou ``data_publicacao_*``, a busca vai por ela, que
    procura ``pesquisa`` como expressão exata, sem os operadores da busca
    simples, e aceita ``pesquisa`` vazia.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    buscar_em: Literal["ementa", "inteiro_teor", "numero"] = "ementa"
    classe: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    revisor: str | None = None
    assunto: str | None = None


class OutputCJSGSTM(OutputCJSGBase, OutputDataPublicacaoMixin):
    """Colunas de uma linha do DataFrame de ``STMScraper.cjsg``.

    Reflete ``stm.parse.cjsg_parse_manager``. Só ``processo``, ``classe``,
    ``relator`` e ``data_julgamento`` vêm em todo documento; os demais campos
    ficam vazios quando o portal não os publica.
    """

    id_documento: str | None = None
    classe: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    revisor: str | None = None
    assunto: str | None = None
    data_autuacao: date | str | None = None
    url_inteiro_teor: str | None = None


class InputBaixarInteirosTeoresSTM(RetomadaMixin):
    """Assinatura pública de ``STMScraper.baixar_inteiros_teores``.

    O schema documenta a assinatura pública; o client o valida só com
    ``retomada``, para a busca da pasta.
    """

    cjsg: pd.DataFrame
    diretorio: str | None = None

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarInteirosTeoresSTM(OutputCJSGSTM):
    """Colunas de ``STMScraper.baixar_inteiros_teores``: as do :class:`OutputCJSGSTM`, o caminho do PDF e o motivo.

    Descreve o retorno quando a entrada é o DataFrame do ``cjsg``; com outra
    tabela, as colunas dela seguem por ``extra='allow'``, e as obrigatórias do
    ``cjsg`` podem faltar.
    """

    caminho_inteiro_teor: str | None = None
    motivo_falha: str | None = None
