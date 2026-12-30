"""Schemas do ``cjsg`` e do ``baixar_acordaos`` do TJPR."""
from __future__ import annotations

from pydantic import Field, StrictBool, field_validator

from ...schemas import (
    BuscarEm,
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NoneUsaOPadrao,
    OutputCJSGBase,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia, TipoDaDecisao
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase


def exigir_bool_incluir_corte_idh(valor: object) -> None:
    """Recusa ``incluir_corte_idh`` que não é ``bool``, com ``TypeError``.

    O parser usa a verdade do Python, e ``"false"`` ligaria a opção. Chamada
    pelo validator de :class:`InputCJSGTJPR` e por ``TJPRScraper.cjsg_parse``,
    que não tem schema. ``TypeError`` não vira ``ValidationError`` no pydantic,
    e o tipo levantado continua o de antes do schema.
    """
    if not isinstance(valor, bool):
        raise TypeError(f"incluir_corte_idh deve ser bool, recebeu {type(valor).__name__}.")


class InputCJSGTJPR(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJPRScraper.cjsg`."""

    buscar_em: NoneUsaOPadrao[BuscarEm] = Field(
        default="ementa",
        description="``inteiro_teor`` procura no texto da decisão e na ementa, e é o que acha as monocráticas sem "
        "ementa; ``None`` usa o padrão.",
    )
    # Não vai na requisição: está no schema para entrar na identidade da pasta de ``retomada``.
    incluir_corte_idh: StrictBool = Field(
        default=False,
        description="Mantém os precedentes da Corte IDH que o portal mistura à tabela; neles, os filtros de data "
        "não valem. Só no ``cjsg``.",
    )
    incluir_inteiro_teor: StrictBool = Field(
        default=False,
        description="Traz o texto inteiro de cada decisão na coluna ``inteiro_teor``, que vem no mesmo pedido das "
        "ementas completas.",
    )

    @field_validator("incluir_corte_idh", mode="before")
    @classmethod
    def _incluir_corte_idh_bool(cls, valor: object) -> object:
        exigir_bool_incluir_corte_idh(valor)
        return valor


class OutputCJSGTJPR(OutputCJSGBase, OutputRelatoriaMixin):
    """Colunas de :meth:`TJPRScraper.cjsg`."""

    # Opcional só por causa das linhas da Corte IDH, que não têm processo.
    processo: str | None = None  # type: ignore[assignment]
    instancia: Instancia | None = None
    id_documento: str | None = None
    tipo_decisao: TipoDaDecisao | None = None
    tipo_decisao_portal: str | None = None
    url_documento: str | None = None
    inteiro_teor: str | None = None
    fonte: str | None = None
    caso: str | None = None


class InputBaixarAcordaosTJPR(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJPRScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJPR(OutputBaixarAcordaosBase, OutputCJSGTJPR):
    """Colunas de :meth:`TJPRScraper.baixar_acordaos`: as do :class:`OutputCJSGTJPR`, o arquivo e o motivo."""
