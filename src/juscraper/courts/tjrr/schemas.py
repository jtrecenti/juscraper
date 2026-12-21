"""Schemas do ``cjsg`` do TJRR."""
from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import Field, field_validator

from ...schemas import (
    NomeOuLista,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
    UmaDataSoMixin,
)
from ...utils.cnj import clean_cnj

# Digitos com os separadores da mascara: o texto com letra nao vira busca so pelos digitos.
_NUMERO_COM_MASCARA = re.compile(r"[\d.\-\s]+")


class InputCJSGTJRR(SearchBase, UmaDataSoMixin, RetomadaMixin):
    """Filtros do ``cjsg`` do TJRR.

    O portal tem um intervalo de datas só: ``data_julgamento_*`` e
    ``data_publicacao_*`` juntos levantam ``ValidationError``.
    """

    relator: NomeOuLista = Field(
        default=None,
        description='Nome regimental, como na coluna ``relator`` (``"ALMIRO PADILHA"``), ou lista deles; vale '
        "para as listas de 2º grau, da Turma Recursal e dos aposentados e ex-convocados.",
    )
    orgao_julgador: Annotated[list | None, SemItemVazio] = Field(
        default=None, description='Códigos do órgão, como ``["PRIMEIRA_TURMA_CIVEL"]``.'
    )
    classe: str | None = Field(
        default=None,
        description="Espécie de recurso como no formulário, como ``Apelação Cível``, que a coluna ``classe`` "
        "traz como ``AC - Apelação Cível``.",
    )
    numero_processo: str | None = Field(
        default=None, description="CNJ (20 dígitos) ou SISCOM (13), com ou sem máscara."
    )

    @field_validator("numero_processo")
    @classmethod
    def _numero_siscom_ou_projudi(cls, valor: str | None) -> str | None:
        # O campo do portal aceita o numero SISCOM (13 digitos) ou o PROJUDI/CNJ
        # (20), com ou sem mascara; o download manda so os digitos.
        if valor is not None and (not _NUMERO_COM_MASCARA.fullmatch(valor) or len(clean_cnj(valor)) not in (13, 20)):
            raise ValueError(
                f"numero_processo precisa do numero SISCOM (13 digitos) ou CNJ (20), com ou sem a mascara: {valor!r}."
            )
        return valor


class OutputCJSGTJRR(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJRRScraper.cjsg`; ``tipo_decisao`` diz de que tabela do portal veio a linha."""

    classe: str | None = None
    tipo_decisao: Literal["acordao", "monocratica"] | None = None
