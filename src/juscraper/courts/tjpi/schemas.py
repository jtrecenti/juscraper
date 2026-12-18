"""Pydantic schemas for TJPI scraper endpoints."""
from __future__ import annotations

import unicodedata
from typing import ClassVar, Literal

from pydantic import field_validator, model_validator

from ...core.avisos import avisar
from ...schemas import OutputCJSGBase, SearchBase
from ...schemas.mixins import DataJulgamentoMixin, RetomadaMixin
from ...utils.params import exigir_algum_criterio

TipoTJPI = Literal["", "Acórdão", "Decisão Terminativa", "Súmula", "Tese de Turma de Uniformização"]
"""Opções do filtro ``tipo`` no formulário do portal; vazio (ou ``None``) busca todos os tipos."""

# Valores sem acento que a docstring do ``tipo`` indicava até dezembro de 2026 e
# que o portal não reconhece: mapeados para o valor do formulário, com aviso.
_TIPO_SEM_ACENTO = {
    "Acordao": "Acórdão",
    "Decisao Terminativa": "Decisão Terminativa",
    "Sumula": "Súmula",
}


class InputCJSGTJPI(SearchBase, DataJulgamentoMixin, RetomadaMixin):
    """Accepted input for TJPI ``cjsg`` / ``cjsg_download``.

    Wired em :meth:`juscraper.courts.tjpi.client.TJPIScraper.cjsg_download`
    desde o #183 — kwargs desconhecidos viram :class:`TypeError` em ambos
    ``cjsg`` e ``cjsg_download``. ``cjsg`` e wrapper trivial
    (``download → parse``).

    Endpoint HTML (JusPI, server-rendered). ``data_julgamento_inicio``/``data_julgamento_fim``
    (ISO ``YYYY-MM-DD``) sao mapeados para ``data_min``/``data_max`` no
    GET por ``build_cjsg_params`` (refs #94, #125). O backend nao expoe filtro de data
    de publicacao, entao ``DataPublicacaoMixin`` nao e herdado: passar
    ``data_publicacao_*`` levanta ``TypeError`` via ``extra="forbid"``.

    ``pesquisa`` vazia, ou só com espaços, levanta ``ValidationError`` antes
    da requisição: o portal não busca sem termo, nem só com os filtros.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    # Opções do ``<select name="tipo">`` do formulário. O portal compara o
    # valor exato: sem acento ("Acordao", "Decisao Terminativa") devolve 0
    # resultados sem erro (17/12/2026). Os três sem acento que a docstring
    # indicava viram o valor do portal, com aviso; os demais são recusados.
    tipo: TipoTJPI | None = None
    relator: str | None = None
    classe: str | None = None
    orgao: str | None = None

    @field_validator("tipo", mode="before")
    @classmethod
    def _tipo_do_formulario(cls, valor: object) -> object:
        if not isinstance(valor, str):
            return valor
        valor = unicodedata.normalize("NFC", valor)
        if valor in _TIPO_SEM_ACENTO:
            novo = _TIPO_SEM_ACENTO[valor]
            avisar(
                f'tipo="{valor}" está obsoleto: o portal só reconhece o valor com acento, '
                f'tipo="{novo}". O juscraper o troca por ora; passe o valor com acento.',
                DeprecationWarning,
            )
            return novo
        return valor

    @model_validator(mode="after")
    def _exige_termo(self) -> InputCJSGTJPI:
        # Sondagem de 01/12/2026: ``q`` vazio devolve HTTP 200 com só a moldura
        # da página (4,5 KB), sem resultados nem o aviso de busca vazia, também
        # com data, tipo, classe ou órgão, que com um termo filtram normalmente.
        exigir_algum_criterio(
            "TJPI cjsg",
            "Sem termo de busca, o portal devolve só a moldura da página, sem resultados nem aviso, "
            "mesmo com os filtros.",
            pesquisa=self.pesquisa,
        )
        return self


class OutputCJSGTJPI(OutputCJSGBase):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJPIScraper.cjsg`.

    Reflete ``tjpi.parse.cjsg_parse_manager`` — parser HTML do JusPI.
    ``data_julgamento`` nao e extraido (apenas ``data_publicacao``).
    """

    tipo: str | None = None
    data_publicacao: str | None = None
    resumo: str | None = None
    inteiro_teor: str | None = None
    classe: str | None = None
    assunto: str | None = None
