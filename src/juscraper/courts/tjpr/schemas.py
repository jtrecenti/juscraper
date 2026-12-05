"""Pydantic schemas for TJPR scraper endpoints.

Wired em :meth:`juscraper.courts.tjpr.client.TJPRScraper.cjsg_download`
desde o lote L5 do #165 (relocalizado pelo #183) — kwargs desconhecidos
viram :class:`TypeError` em ambos ``cjsg`` e ``cjsg_download``. ``cjsg``
e wrapper trivial (``download → parse``).
"""
from __future__ import annotations

from pydantic import StrictBool, field_validator

from ...schemas import (
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)


def exigir_bool_incluir_corte_idh(valor: object) -> None:
    """Recusa ``incluir_corte_idh`` que não é ``bool``, com ``TypeError``.

    O parser usa a verdade do Python, e ``"false"`` ligaria a opção. Chamada
    pelo validator de :class:`InputCJSGTJPR` e por ``TJPRScraper.cjsg_parse``,
    que não tem schema. ``TypeError`` não vira ``ValidationError`` no pydantic,
    e o tipo levantado continua o de antes do schema.
    """
    if not isinstance(valor, bool):
        raise TypeError(f"incluir_corte_idh deve ser bool, recebeu {type(valor).__name__}.")


class InputCJSGTJPR(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Accepted input for TJPR ``cjsg`` / ``cjsg_download``.

    Endpoint JSP custom do portal do TJPR. Kwargs desconhecidos caem aqui e
    sao rejeitados por ``extra="forbid"`` herdado de :class:`SearchBase`.
    Filtros de data herdados dos mixins.

    O TJPR nao expoe filtros estruturados alem de ``pesquisa``/``paginas``
    e datas — os demais filtros do portal sao parametros internos do
    fluxo JSP (session, jsessionid, etc.), nao parte da API publica.

    ``incluir_corte_idh`` so vale para ``cjsg``: nao entra na requisicao, e
    ``cjsg_download`` o recusa com ``TypeError``. O ``cjsg`` o passa ao
    schema para ele entrar na identidade da pasta de ``retomada``, que
    guarda a tabela lida com ou sem a Corte IDH.
    """

    incluir_corte_idh: StrictBool = False

    @field_validator("incluir_corte_idh", mode="before")
    @classmethod
    def _incluir_corte_idh_bool(cls, valor: object) -> object:
        exigir_bool_incluir_corte_idh(valor)
        return valor


class OutputCJSGTJPR(OutputCJSGBase, OutputRelatoriaMixin):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJPRScraper.cjsg`.

    Reflete ``tjpr.parse.cjsg_parse`` — parser HTML do portal do TJPR.
    ``data_publicacao`` nao e extraida (apenas ``data_julgamento``).

    ``fonte`` e ``caso`` so aparecem com ``incluir_corte_idh=True``; ver
    :meth:`TJPRScraper.cjsg`.
    """

    # Opcional so por causa das linhas da Corte IDH, que nao tem processo.
    processo: str | None = None  # type: ignore[assignment]
    fonte: str | None = None
    caso: str | None = None
