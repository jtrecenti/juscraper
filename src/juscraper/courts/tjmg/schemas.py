"""Pydantic schemas for TJMG scraper endpoints.

Wired em :mod:`juscraper.courts.tjmg.client` via
:func:`juscraper.utils.params.apply_input_pipeline_search` (refs #93/#165).
A lista de campos bate byte-a-byte com a assinatura publica de
:meth:`TJMGScraper.cjsg` / :meth:`TJMGScraper.cjsg_download`.
"""
from __future__ import annotations

import datetime
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, model_validator

from ...schemas import (
    AutoChunkMixin,
    CnjInputBase,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NumeroDeProcessoConferido,
    OutputCJSGBase,
    OutputCnjConsultaBase,
    OutputDataPublicacaoMixin,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
)
from ...schemas.consulta import RECUSA_ID_CNJ
from ...schemas.lote import IdsDoLote
from ...utils.pagination import ImpressaoNaIdentidade
from ...utils.params import exigir_algum_criterio

#: Tamanhos do numero do ``cposg``: o CNJ (20) e o numero interno do TJMG (17).
DIGITOS_TJMG = (17, 20)


def _nome_vira_lista(valor: object) -> object:
    """Um nome vira lista; o nome em branco e o item vazio, :data:`SemItemVazio` já tratou."""
    return [valor] if isinstance(valor, str) else valor


# Um nome ou uma lista de nomes de opcoes do formulario; o download os resolve nos codigos.
# O nome em branco e filtro ausente, e o item vazio na lista e recusado (:data:`SemItemVazio`).
NomesDoFormulario = Annotated[
    list[str] | None,
    BeforeValidator(_nome_vira_lista, json_schema_input_type=str | list[str] | None),
    SemItemVazio,
]


class InputCJSGTJMG(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, AutoChunkMixin, RetomadaMixin):
    """Accepted input for TJMG ``cjsg`` / ``cjsg_download``.

    Endpoint HTML com captcha numerico de 5 digitos decodificado via
    ``txtcaptcha``. Kwargs desconhecidos sao rejeitados por
    ``extra="forbid"`` herdado de :class:`SearchBase`. Filtros de data herdados dos mixins.
    ``auto_chunk`` (de :class:`AutoChunkMixin`) divide por data de julgamento a busca que o
    portal recusa por passar de 5.000 resultados ("muitos resultados").
    ``retomada`` (de :class:`RetomadaMixin`) é a pasta da coleta retomável.
    ``pesquisa`` vazia, ou so com espacos, levanta ``ValidationError`` antes
    do captcha, salvo com ``orgao_julgador`` ou ``relator``: o formulario exige
    as palavras ou um campo do grupo obrigatorio (orgao julgador, relator,
    referencia legislativa).
    ``orgao_julgador``, ``relator``, ``classe`` e ``assunto`` recebem nomes,
    como no formulario, e viram lista; o download os resolve nos codigos das
    opcoes do formulario.
    """

    pesquisar_por: Literal["ementa", "acordao"] = "ementa"
    order_by: Literal[0, 1, 2, "0", "1", "2"] = 2
    tamanho_pagina: Literal[10, 20, 50] = 10
    orgao_julgador: NomesDoFormulario = None
    relator: NomesDoFormulario = None
    classe: NomesDoFormulario = None
    assunto: NomesDoFormulario = None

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
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJMGScraper.cjsg`.

    Reflete ``tjmg.parse.cjsg_parse``. TJMG nao entrega ``orgao_julgador``
    no HTML; extensoes internas (``processo_interno``, ``proc_ano``,
    ``proc_numero``) sao IDs do sistema interno do TJ.
    """

    processo_interno: str | None = None
    tipo_ato: str | None = None
    relator: str | None = None
    proc_ano: str | None = None
    proc_numero: str | None = None


class InputCPOSGTJMG(CnjInputBase, RetomadaMixin):
    """Accepted input for :meth:`TJMGScraper.cposg` / :meth:`TJMGScraper.cposg_download`.

    ``id_cnj`` aceita CNJ (20 digitos) ou numero TJMG (17 digitos, ex.:
    ``1.0000.26.408376-7/001`` — a coluna ``processo_interno`` do ``cjsg``),
    solto ou numa colecao. Mascara e opcional. O numero solto invalido levanta
    ``ValidationError``; na colecao, o item invalido vira a linha
    ``entrada_invalida``, sem pedido.
    """

    id_cnj: Annotated[
        list[Any],
        IdsDoLote(str, recusa=RECUSA_ID_CNJ),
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
