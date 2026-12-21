"""Schemas do ``cjsg`` e do ``cposg`` do TJMG."""
from __future__ import annotations

import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from ...schemas import (
    AutoChunkMixin,
    CnjInputBase,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NomeOuLista,
    NumeroDeProcessoConferido,
    OutputCJSGBase,
    OutputCnjConsultaBase,
    OutputDataPublicacaoMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.consulta import IDS_CNJ_DO_LOTE
from ...utils.pagination import ImpressaoNaIdentidade
from ...utils.params import exigir_algum_criterio

#: Tamanhos do numero do ``cposg``: o CNJ (20) e o numero interno do TJMG (17).
DIGITOS_TJMG = (17, 20)


class InputCJSGTJMG(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros do ``cjsg`` do TJMG.

    Sem ``pesquisa``, ``orgao_julgador`` nem ``relator``, levanta ``ValidationError``
    antes do captcha: o formulário exige um deles, e as datas não bastam. Os
    nomes de ``orgao_julgador``, ``relator``, ``classe`` e ``assunto`` viram os
    códigos das opções do formulário no download.
    """

    pesquisar_por: Literal["ementa", "acordao"] = Field(
        default="ementa", description="``acordao`` busca no inteiro teor."
    )
    order_by: Literal[0, 1, 2, "0", "1", "2"] = Field(
        default=2, description="``2`` data de julgamento, ``1`` data de publicação, ``0`` precisão."
    )
    tamanho_pagina: Literal[10, 20, 50] = 10
    orgao_julgador: NomeOuLista = Field(
        default=None,
        description="Nome como no formulário, como ``1ª CÂMARA CÍVEL``; a lista traz os de qualquer um. "
        "Basta sem ``pesquisa``. A tabela não traz o órgão.",
    )
    relator: NomeOuLista = Field(
        default=None,
        description="Nome como no formulário ou na coluna ``relator``, com ou sem ``Des.(a)``, como "
        "``Newton Teixeira Carvalho``; sem ``(JD Convocado)``, traz também a opção com ele. Basta sem ``pesquisa``.",
    )
    classe: NomeOuLista = Field(
        default=None, description="Nome como no formulário e na coluna ``tipo_ato``, como ``Apelação Cível``."
    )
    assunto: NomeOuLista = Field(
        default=None,
        description="Caminho como no formulário, como ``CIVIL > Responsabilidade Civil > Indenização por Dano "
        "Moral``, ou só o último nível, se ele não se repete. A tabela não traz o assunto.",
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
    """Colunas de :meth:`TJMGScraper.cjsg`, sem ``orgao_julgador``, que o portal não traz.

    ``processo_interno``, ``proc_ano`` e ``proc_numero`` são números do sistema interno do TJMG.
    """

    processo_interno: str | None = None
    tipo_ato: str | None = None
    relator: str | None = None
    proc_ano: str | None = None
    proc_numero: str | None = None


class InputCPOSGTJMG(CnjInputBase, RetomadaMixin):
    """Entrada do ``cposg`` do TJMG: CNJ ou número TJMG (17 dígitos), solto ou numa coleção.

    O número solto inválido levanta ``ValidationError``; na coleção, vira a
    linha ``entrada_invalida``, sem pedido.
    """

    id_cnj: Annotated[
        list[Any],
        IDS_CNJ_DO_LOTE,
        NumeroDeProcessoConferido(DIGITOS_TJMG),
        ImpressaoNaIdentidade(),
    ]


class OutputCPOSGTJMG(OutputCnjConsultaBase):
    """Colunas de uma linha do DataFrame de :meth:`TJMGScraper.cposg` (uma por recurso).

    Reflete ``tjmg.cposg_parse.cposg_parse``. ``partes`` e uma lista de
    dicts ``{"tipo", "nome", "baixa", "advogados"}``; ``advogados`` e uma
    lista de ``{"oab", "nome"}``, com ``oab`` ``None`` quando ausente.
    Recursos em segredo de justica vem com ``segredo_justica=True`` e os
    demais campos ``None``. ``motivo_falha`` e ``None`` no recurso lido e,
    quando a pagina de partes falhou, traz o motivo dela, com
    ``partes=None`` (vocabulario em :data:`juscraper.core.failures.MOTIVOS_FALHA`).
    O numero sem recurso (nao encontrado ou consulta que falhou) gera uma
    linha so com ``id_cnj`` e ``motivo_falha`` (fora deste contrato).
    """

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
    partes: list[dict] | None = None
    motivo_falha: str | None = None
