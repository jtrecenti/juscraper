"""Schemas do ``cjsg`` e do ``baixar_acordaos`` do TJPR."""
from __future__ import annotations

import re

from pydantic import Field, StrictBool, field_validator, model_validator

from ...common.cnj import clean_cnj, format_cnj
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
from ...schemas.cjsg import Instancia, TipoDaDecisao, avisar_numero_no_termo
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


# O número de antes de 2010, como na coluna ``processo``: "138114-2", "1196654-2" e, com o recurso, "138114-2/01".
# O hífen é exigido: sem ele, o começo de um número CNJ passaria por número antigo.
_NUMERO_ANTIGO_RE = re.compile(r"\d{4,8}-\d(/\d{2})?", re.ASCII)


class InputCJSGTJPR(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJPRScraper.cjsg`."""

    buscar_em: NoneUsaOPadrao[BuscarEm] = Field(
        default="ementa",
        description="``inteiro_teor`` procura no texto da decisão e na ementa, e é o que acha as monocráticas sem "
        "ementa; ``None`` usa o padrão.",
    )
    numero_processo: str | None = Field(
        default=None,
        description="Número CNJ, com ou sem a máscara, ou o antigo, como na coluna ``processo`` (``138114-2``). "
        "Vale junto com os outros filtros; só por ele, passe ``pesquisa=\"\"``.",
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

    @field_validator("numero_processo")
    @classmethod
    def _numero_de_processo(cls, valor: str | None) -> str | None:
        # O portal responde zero, sem erro, ao número incompleto, e tudo ao campo vazio.
        if valor is None:
            return None
        numero = valor.strip()
        if _NUMERO_ANTIGO_RE.fullmatch(numero):
            return numero
        if re.fullmatch(r"[\d.\-\s]+", numero, re.ASCII) and len(clean_cnj(numero)) == 20:
            return format_cnj(numero)
        raise ValueError(
            f"numero_processo inválido: {valor!r}. Passe o número CNJ, com 20 dígitos, ou o antigo, "
            "com o hífen, como 138114-2."
        )

    @model_validator(mode="after")
    def _numero_no_termo(self) -> InputCJSGTJPR:
        if self.numero_processo is None:
            avisar_numero_no_termo(
                "TJPR cjsg",
                self.pesquisa,
                "O portal o procura no texto, e parte das decisões não cita o próprio número: o resultado vazio não "
                "quer dizer que o processo não está na busca.",
            )
        return self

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
