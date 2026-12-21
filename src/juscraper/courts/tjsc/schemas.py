"""Pydantic schemas for TJSC scraper endpoints."""
from __future__ import annotations

from typing import ClassVar

from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)


class InputCJSGTJSC(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Accepted input for TJSC ``cjsg`` / ``cjsg_download``.

    Wired em :meth:`juscraper.courts.tjsc.client.TJSCScraper.cjsg_download`
    desde o #183 — kwargs desconhecidos viram :class:`TypeError` em ambos
    ``cjsg`` e ``cjsg_download``. ``cjsg`` e wrapper trivial
    (``download → parse``).

    Endpoint HTML (eproc). Filtros de data herdados dos mixins. Backend
    espera ``DD/MM/YYYY``: em ``YYYY-MM-DD``
    a busca volta vazia (#495).
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    # O portal recebe "E" (ementa) ou "I" (inteiro teor) em ``rdoCampo``.
    buscar_em: BuscarEm = "ementa"
    processo: str | None = None


class OutputCJSGTJSC(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJSCScraper.cjsg`.

    Reflete ``tjsc.parse.cjsg_parse_manager`` — parser HTML do eproc.
    Quando o item traz apenas a ``decisao`` (e nao a ``ementa``), o parser
    usa o texto de ``decisao`` como ``ementa``. ``classe`` vem do ``<span>``
    ``<código> - <classe>`` do campo PROCESSO, sem o código e com a grafia do
    portal (``ApCiv - Apelação`` vira ``Apelação``).

    ``data_julgamento`` e ``data_publicacao`` vêm vazias quando o portal não
    tem a data: ele grava o julgamento que falta como 01/01/1900
    (``tjsc.parse.DATA_AUSENTE``), que sai como a célula sem data.
    """

    classe: str | None = None
    uf: str | None = None
    decisao: str | None = None
