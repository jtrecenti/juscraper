"""Schemas pydantic do eSAJ: ``cjsg`` (TJAC/TJAL/TJAM/TJCE/TJMS), ``cjpg`` (TJSP/TJMS) e downloads em lote.

O ``cjsg`` do TJSP diverge (``baixar_sg`` em vez de ``origem``, sem
``data_publicacao_*``) e tem schema próprio em
``juscraper.courts.tjsp.schemas``. Os schemas do ``cjpg`` servem a todo
tribunal construído sobre :class:`~juscraper.courts._esaj.cjpg.EsajCjpgScraper`.
Os de ``baixar_acordaos``, ``baixar_acordaos_por_processo`` e ``baixar_sentencas`` servem às bases de
:mod:`~juscraper.courts._esaj.acordao`, :mod:`~juscraper.courts._esaj.acordao_cjsg`
e :mod:`~juscraper.courts._esaj.sentenca`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, model_validator

from ...schemas import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    IdFiltro,
    IdFiltroUnico,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import OutputCJSGBase
from ...utils.cnj import clean_cnj
from ...utils.params import exigir_algum_criterio


class InputCJSGEsajBase(SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Campos do ``cjsg`` que a base eSAJ le em todo tribunal.

    Tipo de :attr:`~juscraper.courts._esaj.base.EsajSearchScraper.INPUT_CJSG`:
    o schema de cada tribunal herda daqui, e o codigo compartilhado le
    ``data_julgamento_*``, ``auto_chunk``, ``tipo_decisao``, ``paginas`` e
    os filtros do formulario sem depender do schema concreto.

    ``classe``/``assunto``/``orgao_julgador`` aceitam ``int``, ``str`` ou
    ``list[int | str]`` via :data:`IdFiltro` (refs #232). ``comarca`` aceita
    ``int`` ou ``str`` (single-value, backend ``cdComarca``).
    """

    tipo_decisao: Literal["acordao", "monocratica"] = "acordao"
    ementa: str | None = None
    numero_recurso: str | None = None
    classe: IdFiltro = None
    assunto: IdFiltro = None
    comarca: IdFiltroUnico = None
    orgao_julgador: IdFiltro = None


class InputCJSGEsajPuro(InputCJSGEsajBase, DataPublicacaoMixin):  # pylint: disable=too-many-ancestors - filtros por mixins
    """Accepted input for TJAC/TJAL/TJAM/TJCE/TJMS ``cjsg``.

    Inherits ``extra='forbid'`` from :class:`SearchBase`, so unknown keyword
    arguments raise ``ValidationError`` instead of being silently ignored.
    Herda tambem os filtros de data de julgamento e de publicacao via
    :class:`DataJulgamentoMixin` / :class:`DataPublicacaoMixin`, e os
    filtros do formulario (``classe``, ``comarca`` etc.) via
    :class:`InputCJSGEsajBase`.
    """

    origem: Literal["T", "R"] = "T"


class OutputCJSGEsajBase(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas que o parser ``cjsg`` compartilhado do eSAJ entrega em todo tribunal.

    Base de :class:`OutputCJSGEsaj` (TJAC/TJAL/TJAM/TJCE/TJMS) e de
    :class:`~juscraper.courts.tjsp.schemas.OutputCJSGTJSP`. Minimo:
    ``processo``, ``ementa`` (de :class:`OutputCJSGBase`); ``relator`` /
    ``orgao_julgador`` via :class:`OutputRelatoriaMixin` (o rotulo HTML
    ``"Relator(a):"`` vira ``relator``); ``data_publicacao`` via
    :class:`OutputDataPublicacaoMixin`, quando presente. ``extra='allow'``
    e herdado, entao colunas proprias de um tribunal nao quebram a validacao.
    """

    cd_acordao: str | None = None
    cd_foro: str | None = None
    # Rótulos do HTML de resultado: "Classe/Assunto:" e "Comarca:".
    classe_assunto: str | None = None
    comarca: str | None = None


class OutputCJSGEsaj(OutputCJSGEsajBase):
    """Columns observable in eSAJ cjsg DataFrames (TJAC/TJAL/TJAM/TJCE/TJMS).

    Herda as colunas do parser compartilhado de :class:`OutputCJSGEsajBase`
    e acrescenta ``classe``: algumas paginas do TJMS trazem o rotulo
    ``"Classe:"`` sozinho, em vez de ``"Classe/Assunto:"``.
    """

    classe: str | None = None


class InputCJPGEsaj(SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Entrada aceita pelo ``cjpg`` do eSAJ (TJSP e TJMS); kwarg desconhecido falha por ``extra='forbid'``.

    Sobrescreve ``pesquisa`` com default vazio porque o eSAJ permite buscar
    so por filtros (ex.: ``classe=[417]``) sem termo textual. Sem termo nem
    filtro, levanta ``ValidationError`` antes da requisicao: o eSAJ recusa a
    busca com "Preencha ao menos um campo de pesquisa.".

    ``classe``/``assunto``/``vara`` aceitam ``int``, ``str`` ou
    ``list[int | str]`` via :data:`IdFiltro` (refs #232). Nomes canonicos
    seguem o singular do projeto; os plurais ``classes``/``assuntos``/``varas``
    falham por ``extra='forbid'``.
    """

    pesquisa: str = ""
    classe: IdFiltro = None
    assunto: IdFiltro = None
    vara: IdFiltro = None
    id_processo: str | None = None

    @model_validator(mode="after")
    def _exige_campo(self) -> InputCJPGEsaj:
        # Sondagem de 30/11 e 01/12/2026 no TJSP e no TJMS: sem campo, o
        # formulario volta com "Preencha ao menos um campo de pesquisa." em
        # ``#mensagemRetorno``; so com a data ou so com a classe, a busca roda.
        exigir_algum_criterio(
            "eSAJ cjpg",
            'Sem campo preenchido, o portal recusa a busca com "Preencha ao menos um campo de pesquisa."',
            pesquisa=self.pesquisa,
            classe=self.classe,
            assunto=self.assunto,
            vara=self.vara,
            # O download manda só os dígitos (``clean_cnj``): sem eles, o campo vai vazio.
            id_processo=clean_cnj(self.id_processo) if self.id_processo else None,
            data_julgamento_inicio=self.data_julgamento_inicio,
            data_julgamento_fim=self.data_julgamento_fim,
        )
        return self


class OutputCJPGEsaj(BaseModel):
    """Colunas observaveis numa linha do DataFrame do ``cjpg`` do eSAJ (TJSP e TJMS).

    Reflete :mod:`juscraper.courts._esaj.cjpg_parse`. Diferente do ``cjsg``,
    ``cjpg`` nao entrega ementa nem ``processo`` formatado em CNJ — so o par
    de IDs internos (``id_processo`` / ``cd_processo``) que permitem seguir
    para a consulta de 1o grau.

    O juiz que proferiu a decisao (rotulo ``"Magistrado:"`` na pagina) sai em
    ``relator``, o nome canonico do ``cjsg``. O campo e declarado aqui, e nao
    herdado de ``OutputRelatoriaMixin``, porque o mixin traz tambem
    ``orgao_julgador``, que o ``cjpg`` nao tem.
    """

    id_processo: str
    # Rótulos da tabela de cada processo, como saem de ``_extrair_dados_processo``.
    classe: str | None = None
    assunto: str | None = None
    comarca: str | None = None
    foro: str | None = None
    vara: str | None = None
    data_disponibilizacao: str | None = None
    decisao: str | None = None
    cd_processo: str | None = None
    cd_foro: str | None = None
    nm_alias: str | None = None
    cd_documento: str | None = None
    relator: str | None = None

    model_config = ConfigDict(extra="allow")


class InputBaixarAcordaosEsaj(RetomadaMixin):
    """Assinatura pública dos downloads de acórdão em lote, nas duas rotas.

    ``baixar_acordaos`` (TJCE, TJMS e TJSP) lê o ``cd_acordao`` do ``cjsg``
    (:class:`~juscraper.courts._esaj.acordao_cjsg.EsajAcordaoCjsgScraper`);
    ``baixar_acordaos_por_processo`` (TJAC e TJSP) segue a movimentação do
    processo (:class:`~juscraper.courts._esaj.acordao.EsajAcordaoScraper`). A
    assinatura é a mesma; muda só a coluna do ``cjsg`` que cada um lê. O schema
    documenta a assinatura pública; o client o valida só com ``retomada``, para a
    busca da pasta.
    """

    cjsg: pd.DataFrame
    diretorio: str | Path | None = None

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarAcordaosBase(BaseModel):
    """Colunas que os downloads de acórdão em lote acrescentam ao ``cjsg``: o caminho do PDF e o motivo da falha.

    Os Output de ``baixar_acordaos`` e ``baixar_acordaos_por_processo`` herdam desta base e do Output do ``cjsg``
    do tribunal. Descrevem o retorno quando a entrada é o DataFrame do
    ``cjsg``; com outra tabela, as colunas dela seguem por ``extra='allow'``,
    e as obrigatórias do ``cjsg`` podem faltar.
    """

    caminho_acordao: str | None = None
    motivo_falha: str | None = None


class OutputBaixarAcordaosEsaj(OutputBaixarAcordaosBase, OutputCJSGEsaj):
    """Colunas de ``baixar_acordaos`` (TJCE, TJMS) e ``baixar_acordaos_por_processo`` (TJAC).

    As do :class:`OutputCJSGEsaj`, mais as da base.
    """


class InputBaixarSentencasEsaj(RetomadaMixin):
    """Assinatura pública de ``baixar_sentencas`` (TJSP e TJMS).

    Base :class:`~juscraper.courts._esaj.sentenca.EsajSentencaScraper`. O
    schema documenta a assinatura pública; o client o valida só com
    ``retomada``, para a busca da pasta.
    """

    cjpg: pd.DataFrame
    diretorio: str | Path | None = None

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarSentencasEsaj(OutputCJPGEsaj):
    """Colunas de ``baixar_sentencas``: as do :class:`OutputCJPGEsaj`, mais o caminho do PDF e o motivo da falha.

    Descreve o retorno quando a entrada é o DataFrame do ``cjpg``; com outra
    tabela, as colunas dela seguem por ``extra='allow'``, e as obrigatórias do
    ``cjpg`` podem faltar.
    """

    caminho_sentenca: str | None = None
    motivo_falha: str | None = None
