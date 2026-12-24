"""Schemas do ``cjsg`` do TJRR."""
from __future__ import annotations

import re
from datetime import date
from typing import Annotated, ClassVar, Literal

from pydantic import Field, field_validator, model_validator

from ...common.cnj import clean_cnj
from ...common.datas import ler_data_br
from ...schemas import (
    DiretorioMixin,
    NomeOuLista,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
    UmaDataSoMixin,
)

# Digitos com os separadores da mascara: o texto com letra nao vira busca so pelos digitos.
_NUMERO_COM_MASCARA = re.compile(r"[\d.\-\s]+")

_CAMPOS_DE_DATA = ("data_julgamento_inicio", "data_julgamento_fim", "data_publicacao_inicio", "data_publicacao_fim")


class InputCJSGTJRR(SearchBase, UmaDataSoMixin, RetomadaMixin, DiretorioMixin):
    """Filtros de :meth:`TJRRScraper.cjsg`; com ``diretorio``, a pasta dos PDFs das decisões monocráticas."""

    # A data mais antiga que o portal aceita, no início e no fim do intervalo; o
    # pipeline de entrada completa com ela o início de quem passa só o fim. O
    # calendário do formulário declara ``minDate:"01/01/2006"`` nas duas datas, e o
    # servidor segue a regra: em 21/12/2026, 01/01/2006 a 31/01/2006 trouxe a
    # decisão de 24/01/2006, e o mesmo pedido com 31/12/2005 no início ou no fim,
    # no julgamento ou na publicação, devolveu o formulário no lugar da busca. O
    # ``maxDate:"today"`` do calendário é só do navegador: o fim no futuro passa.
    PISO_DA_DATA: ClassVar[date] = date(2006, 1, 1)

    relator: NomeOuLista = Field(
        default=None,
        description='Nome regimental, como na coluna ``relator`` (``"ALMIRO PADILHA"``); vale para as listas '
        "de 2º grau, da Turma Recursal e dos aposentados e ex-convocados.",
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

    @model_validator(mode="after")
    def _datas_desde_o_minimo_do_portal(self) -> InputCJSGTJRR:
        for campo in _CAMPOS_DE_DATA:
            valor = getattr(self, campo)
            dia = ler_data_br(valor)
            if dia is not None and dia < self.PISO_DA_DATA:
                raise ValueError(
                    f"{campo} ({valor}) é anterior a {self.PISO_DA_DATA:%d/%m/%Y}, a data mais antiga que o portal do "
                    "TJRR aceita; com ela, o portal devolve o formulário no lugar da busca."
                )
        return self


class OutputCJSGTJRR(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJRRScraper.cjsg`; ``tipo_decisao`` diz de que tabela do portal veio a linha."""

    classe: str | None = None
    inteiro_teor: str | None = None
    tipo_decisao: Literal["acordao", "monocratica"] | None = None
    # Só com ``diretorio``: o PDF da monocrática e o motivo da falha dele.
    caminho_inteiro_teor: str | None = None
    motivo_falha: str | None = None
