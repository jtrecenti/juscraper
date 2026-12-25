"""Schemas do ``cjsg``, do ``baixar_acordaos`` e do ``cposg`` do TJMG."""
from __future__ import annotations

import datetime
from typing import Annotated, Any, Literal

import pandas as pd
from pydantic import ConfigDict, Field, model_validator

from ...common.identidade import ImpressaoNaIdentidade
from ...schemas import (
    AutoChunkMixin,
    CnjInputBase,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    NomeOuLista,
    NumeroDeProcessoConferido,
    OutputCJSGBase,
    OutputCnjConsultaBase,
    OutputDataPublicacaoMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import exigir_algum_criterio
from ...schemas.consulta import IDS_CNJ_DO_LOTE

#: Tamanhos do numero do ``cposg``: o CNJ (20) e o numero interno do TJMG (17).
DIGITOS_TJMG = (17, 20)


class InputCJSGTJMG(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros de :meth:`TJMGScraper.cjsg`; o download troca os nomes pelos códigos do formulário."""

    pesquisar_por: Literal["ementa", "acordao"] = Field(
        default="ementa", description="``acordao`` busca no inteiro teor."
    )
    order_by: Literal[0, 1, 2, "0", "1", "2"] = Field(
        default=2, description="``2`` data de julgamento, ``1`` data de publicação, ``0`` precisão."
    )
    tamanho_pagina: Literal[10, 20, 50] = 10
    orgao_julgador: NomeOuLista = Field(
        default=None,
        description="Nome como no formulário, como ``1ª CÂMARA CÍVEL``; a lista traz os de qualquer um.",
    )
    relator: NomeOuLista = Field(
        default=None,
        description="Nome como no formulário ou na coluna ``relator``, com ou sem ``Des.(a)``, como "
        "``Newton Teixeira Carvalho``; sem ``(JD Convocado)``, traz também a opção com ele.",
    )
    classe: NomeOuLista = Field(
        default=None, description="Nome como no formulário e na coluna ``tipo_ato``, como ``Apelação Cível``."
    )
    assunto: NomeOuLista = Field(
        default=None,
        description="Caminho como no formulário, como ``CIVIL > Responsabilidade Civil > Indenização por Dano "
        "Moral``, ou só o último nível, se ele não se repete.",
    )

    @model_validator(mode="after")
    def _exige_palavras(self) -> InputCJSGTJMG:
        # Sondagem de 30/11/2026: sem palavras, o captcha valida e a busca volta
        # ao formulario com "Informe o(a) Criterio de pesquisa "palavras". ...
        # * pelo menos um dos campos e obrigatorio."; as datas nao estao no grupo.
        # Com o órgão julgador ou o relator, a busca sem palavras é listada (18/12/2026: 538 e 114
        # acórdãos de 01 a 15/03/2024); a referência legislativa a biblioteca não envia.
        exigir_algum_criterio(
            "TJMG cjsg",
            'O formulário exige "palavras" ou outro campo do grupo obrigatório (órgão julgador, relator, '
            "referência legislativa); as datas não bastam.",
            pesquisa=self.pesquisa,
            orgao_julgador=self.orgao_julgador,
            relator=self.relator,
        )
        return self


class OutputCJSGTJMG(OutputCJSGBase, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJMGScraper.cjsg`."""

    processo_interno: str | None = None
    tipo_ato: str | None = None
    relator: str | None = None
    proc_ano: str | None = None
    proc_numero: str | None = None
    id_acordao: str | None = None


class InputBaixarAcordaosTJMG(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`TJMGScraper.baixar_acordaos`."""

    cjsg: pd.DataFrame

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarAcordaosTJMG(OutputCJSGTJMG):
    """Colunas de :meth:`TJMGScraper.baixar_acordaos`: as do :class:`OutputCJSGTJMG`, o PDF e o motivo."""

    caminho_acordao: str | None = None
    motivo_falha: str | None = None


class InputCPOSGTJMG(CnjInputBase, RetomadaMixin):
    """Filtros de :meth:`TJMGScraper.cposg`."""

    id_cnj: Annotated[
        list[Any],
        IDS_CNJ_DO_LOTE,
        NumeroDeProcessoConferido(DIGITOS_TJMG),
        ImpressaoNaIdentidade(),
    ]


class OutputCPOSGTJMG(OutputCnjConsultaBase):
    """Colunas de :meth:`TJMGScraper.cposg`, uma linha por recurso."""

    processo: str
    processo_interno: str | None = None
    segredo_justica: bool | None = None
    situacao: str | None = None
    secretaria: str | None = None
    classe: str | None = None
    assunto: str | None = None
    orgao_julgador: str | None = None
    data_cadastramento: datetime.date | None = None
    data_distribuicao: datetime.date | None = None
    documento_origem: str | None = None
    tipo_documento_origem: str | None = None
    principal: bool | None = None
    partes: list[dict] | None = None
    motivo_falha: str | None = None
