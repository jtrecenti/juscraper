"""Schemas pydantic do eSAJ: ``cjsg`` (TJAC/TJAL/TJAM/TJCE/TJMS), ``cjpg`` (TJSP/TJMS), ``cpopg`` e downloads em lote.

O ``cjsg`` do TJSP diverge (``baixar_sg`` em vez de ``origem``, sem
``data_publicacao_*``) e tem schema próprio em
``juscraper.courts.tjsp.schemas``. Os schemas do ``cjpg`` servem a todo
tribunal construído sobre :class:`~juscraper.courts._esaj.cjpg.EsajCjpgScraper`.
Os de ``baixar_acordaos``, ``baixar_acordaos_por_processo`` e ``baixar_sentencas`` servem às bases de
:mod:`~juscraper.courts._esaj.acordao`, :mod:`~juscraper.courts._esaj.acordao_cjsg`
e :mod:`~juscraper.courts._esaj.sentenca`. Os do ``cpopg`` servem a
:class:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper` (TJAC, TJAL, TJAM,
TJCE e TJSP); o TJSP acrescenta ``method``.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Literal, Self

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from ...core.avisos import avisar
from ...schemas import (
    AutoChunkMixin,
    CnjInputBase,
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    DownloadPecasMixin,
    IdFiltro,
    OutputCnjConsultaBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import OutputCJSGBase
from ...utils.cnj import clean_cnj
from ...utils.params import exigir_algum_criterio

# Os defaults e as pausas do cjpg moram aqui, no schema que os confere e descreve; o download os importa daqui.
MAX_PASSADAS = 3
"""Passadas pela busca, contando a primeira, por padrão (``max_passadas``).

Na medição de #1089, uma de três perdeu decisões.
"""

TENTATIVAS_NO_ZERO = 5
"""Consultas à busca que volta sem resultados, contando a primeira, por padrão (``tentativas_no_zero``).

Como no pacote ``tjsp``, de José de Jesus Filho, que repete a busca vazia
até cinco vezes, com pausas crescentes de 30 s.
"""

PAUSA_ANTES_DE_CONFIRMAR_ZERO = 10.0
"""Segundos entre a busca que voltou vazia e a segunda consulta que confirma o zero, como no tjsp-criminal (#1089)."""

PAUSA_DO_ZERO = 30.0
"""Base das pausas depois da segunda consulta à busca vazia: 30, 60, 90 s..., como no pacote ``tjsp``."""

ZERO_DEMORADO = 25.0
"""Segundos a partir dos quais a resposta sem resultados tem a marca do tempo estourado do portal (#1089).

Numa rajada de zeros falsos em 16/12/2026, as 16 respostas "nenhum
resultado" a buscas com resultados levaram de 31 a 34 s, como registra o
pacote ``tjsp``, de José de Jesus Filho (cerca de 30 s). Naquela tarde, com
o portal lento, a única resposta certa levou 31 s, e a busca vazia de
verdade, 33 s: o tempo não prova o zero falso, só o torna possível.
"""


class FiltrosComunsEsajMixin(BaseModel):
    """Filtros que o ``cjsg`` e o ``cjpg`` do eSAJ declaram iguais: ``classe``, ``assunto`` e ``relator``.

    Ids de :data:`IdFiltro` (``int``, ``str`` ou lista); a lista de cada um vem
    de :mod:`~juscraper.courts._esaj.pessoas` e das árvores do eSAJ.
    """

    classe: IdFiltro = Field(
        default=None, description="A coluna ``id`` de ``listar_classes()``; com lista, as de qualquer uma."
    )
    assunto: IdFiltro = Field(
        default=None, description="A coluna ``id`` de ``listar_assuntos()``; com lista, os de qualquer um."
    )
    relator: IdFiltro = Field(
        default=None, description="A coluna ``id`` de ``listar_relatores()``; com lista, as decisões de qualquer um."
    )


class InputCJSGEsajBase(
    SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin, FiltrosComunsEsajMixin,
):
    """Campos do ``cjsg`` que a base eSAJ le em todo tribunal.

    Tipo de :attr:`~juscraper.courts._esaj.base.EsajSearchScraper.INPUT_CJSG`:
    o schema de cada tribunal herda daqui, e o codigo compartilhado le
    ``data_julgamento_*``, ``auto_chunk``, ``tipo_decisao``, ``paginas`` e
    os filtros do formulario sem depender do schema concreto. A lista de
    comarcas vai como ``dados.comarcas[<i>].cdComarca``.
    """

    tipo_decisao: Literal["acordao", "monocratica"] = "acordao"
    ementa: str | None = Field(default=None, description="Termo exigido na ementa.")
    numero_recurso: str | None = None
    comarca: IdFiltro = Field(
        default=None, description="A coluna ``id`` de ``listar_comarcas()``; com lista, as de qualquer uma."
    )
    orgao_julgador: IdFiltro = Field(
        default=None, description="A coluna ``id`` de ``listar_orgaos()``; com lista, os de qualquer um."
    )
    juiz_prolator: IdFiltro = Field(
        default=None,
        description="Juiz de primeiro grau que deu a decisão recorrida: a coluna ``id`` de "
        "``listar_juizes_prolatores()``; com lista, as de qualquer um.",
    )


class InputCJSGEsajPuro(InputCJSGEsajBase, DataPublicacaoMixin):  # pylint: disable=too-many-ancestors - filtros por mixins
    """Entrada aceita pelo ``cjsg`` de TJAC, TJAL, TJAM, TJCE e TJMS: a base, mais ``data_publicacao_*`` e ``origem``.

    Kwarg desconhecido falha por ``extra='forbid'``, herdado de :class:`SearchBase`.
    """

    origem: Literal["T", "R"] = Field(default="T", description='``"T"``, segundo grau; ``"R"``, colégio recursal.')


class OutputCJSGEsajBase(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas que o parser ``cjsg`` compartilhado do eSAJ entrega em todo tribunal.

    Base de :class:`OutputCJSGEsaj` (TJAC/TJAL/TJAM/TJCE/TJMS) e de
    :class:`~juscraper.courts.tjsp.schemas.OutputCJSGTJSP`. Minimo:
    ``processo``, ``ementa`` (de :class:`OutputCJSGBase`); ``relator`` /
    ``orgao_julgador`` via :class:`OutputRelatoriaMixin` (o rotulo HTML
    ``"Relator(a):"`` vira ``relator``); ``data_publicacao`` via
    :class:`OutputDataPublicacaoMixin`, quando presente. ``extra='allow'``
    e herdado, entao colunas proprias de um tribunal nao quebram a validacao.

    ``data_julgamento`` e ``data_publicacao`` vêm em texto, como o portal as
    mostra (``DD/MM/AAAA``), e vazias quando o eSAJ não tem a data: ele a
    grava como 30/12/1899 (``_esaj.parse.DATA_AUSENTE``), que sai como a
    célula sem data.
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


class InputCJPGEsaj(
    SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin, FiltrosComunsEsajMixin,
):
    """Entrada aceita pelo ``cjpg`` do eSAJ (TJSP e TJMS); kwarg desconhecido falha por ``extra='forbid'``.

    Sobrescreve ``pesquisa`` com default vazio porque o eSAJ permite buscar
    so por filtros (ex.: ``classe=[417]``) sem termo textual. Sem termo nem
    filtro, levanta ``ValidationError`` antes da requisicao: o eSAJ recusa a
    busca com "Preencha ao menos um campo de pesquisa.".

    Os plurais ``classes``/``assuntos``/``varas`` falham por ``extra='forbid'``.

    ``max_passadas`` (:class:`~juscraper.courts._esaj.cjpg_passadas.PassadasDoCjpg`)
    e ``tentativas_no_zero`` (:func:`~juscraper.courts._esaj.cjpg_download.fetch_cjpg_first_page`)
    ficam fora da busca guardada na pasta de ``retomada`` (``exclude``): não
    mudam o que a busca pede. O teto de 10 poupa o portal, porque cada
    passada pede a busca inteira de novo.
    """

    pesquisa: str = ""
    classe: IdFiltro = Field(
        default=None, description='A coluna ``id`` de ``listar_classes(grau="1")``; com lista, as de qualquer uma.'
    )
    assunto: IdFiltro = Field(
        default=None, description='A coluna ``id`` de ``listar_assuntos(grau="1")``; com lista, os de qualquer um.'
    )
    relator: IdFiltro = Field(
        default=None,
        description='Magistrado que deu a sentença: a coluna ``id`` de ``listar_relatores(grau="1")``; com lista, as '
        "decisões de qualquer um.",
    )
    vara: IdFiltro = Field(
        default=None,
        description='A coluna ``id`` de ``listar_varas()`` (ex.: ``"1-1-1"``); com lista, as de qualquer uma.',
    )
    id_processo: str | None = Field(
        default=None, description="Número CNJ, com ou sem máscara: as decisões de um processo."
    )
    max_passadas: Annotated[
        int,
        Field(
            ge=1,
            le=10,
            exclude=True,
            description="De 1 a 10. O portal embaralha as decisões entre as páginas, e uma passada pode perder "
            "algumas. Na busca inteira (sem ``paginas``, ``retomada`` nem ``count_only``), se as "
            "decisões distintas não chegam ao total anunciado, a busca é percorrida de novo, até ``max_passadas`` "
            "vezes contando a primeira, ou até uma passada não trazer nada novo. ``1`` desliga.",
        ),
    ] = MAX_PASSADAS
    tentativas_no_zero: Annotated[
        int,
        Field(
            ge=1,
            le=10,
            exclude=True,
            description="De 1 a 10. Consultas à busca que volta sem resultados, contando a primeira, com pausas "
            f"crescentes ({PAUSA_ANTES_DE_CONFIRMAR_ZERO:g} s, depois {PAUSA_DO_ZERO:g}, {2 * PAUSA_DO_ZERO:g}, "
            f"{3 * PAUSA_DO_ZERO:g} s); se o último zero demora {ZERO_DEMORADO:g} s ou mais (o tempo estourado do "
            "portal), emite ``UserWarning``. ``1`` desliga a confirmação do zero.",
        ),
    ] = TENTATIVAS_NO_ZERO

    @model_validator(mode="after")
    def _max_passadas_sem_efeito(self, info: ValidationInfo) -> InputCJPGEsaj:
        sem_efeito = [
            nome for nome, ligado in (
                ("paginas", self.paginas is not None),
                ("retomada", self.retomada is not None),
                ("count_only=True", self.count_only),
            ) if ligado
        ]
        if "max_passadas" in self.model_fields_set and sem_efeito:
            metodo = info.context.get("metodo") if isinstance(info.context, Mapping) else None
            prefixo = f"{metodo}: " if metodo else ""
            avisar(
                f"{prefixo}max_passadas={self.max_passadas} não tem efeito com {' e '.join(sem_efeito)}: "
                "as novas passadas só correm na busca inteira, sem paginas, retomada nem count_only."
            )
        return self

    @model_validator(mode="after")
    def _exige_campo(self) -> InputCJPGEsaj:
        self._exigir_criterio()
        return self

    def _exigir_criterio(self) -> None:
        """Recusa a busca sem campo; o TJSP a troca pela do eproc com ``fonte="eproc"``."""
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
            # 17/12/2026, TJMS: só com o magistrado, a busca roda (7.249 sentenças).
            relator=self.relator,
            # O download manda só os dígitos (``clean_cnj``): sem eles, o campo vai vazio.
            id_processo=clean_cnj(self.id_processo) if self.id_processo else None,
            data_julgamento_inicio=self.data_julgamento_inicio,
            data_julgamento_fim=self.data_julgamento_fim,
        )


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

    ``data_disponibilizacao`` vem em texto (``DD/MM/AAAA``) e vazia quando o
    eSAJ não tem a data, gravada por ele como 30/12/1899
    (``_esaj.parse.DATA_AUSENTE``).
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


class InputBaixarAcordaosEsaj(DiretorioMixin, RetomadaMixin):
    """Assinatura pública dos downloads de acórdão em lote, nas duas rotas.

    ``baixar_acordaos`` (TJCE, TJMS e TJSP) lê o ``cd_acordao`` do ``cjsg``
    (:class:`~juscraper.courts._esaj.acordao_cjsg.EsajAcordaoCjsgScraper`);
    ``baixar_acordaos_por_processo`` (TJAC, TJAL, TJAM e TJSP) segue a movimentação do
    processo (:class:`~juscraper.courts._esaj.acordao.EsajAcordaoScraper`). A
    assinatura é a mesma; muda só a coluna do ``cjsg`` que cada um lê. O método
    valida a entrada por este schema antes do primeiro pedido.
    """

    cjsg: pd.DataFrame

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
    """Colunas de ``baixar_acordaos`` (TJCE, TJMS) e ``baixar_acordaos_por_processo`` (TJAC, TJAL e TJAM).

    As do :class:`OutputCJSGEsaj`, mais as da base.
    """


class InputBaixarSentencasEsaj(DiretorioMixin, RetomadaMixin):
    """Assinatura pública de ``baixar_sentencas`` (TJSP e TJMS).

    Base :class:`~juscraper.courts._esaj.sentenca.EsajSentencaScraper`. O
    método valida a entrada por este schema antes do primeiro pedido.
    """

    cjpg: pd.DataFrame

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarSentencasEsaj(OutputCJPGEsaj):
    """Colunas de ``baixar_sentencas``: as do :class:`OutputCJPGEsaj`, mais o caminho do PDF e o motivo da falha.

    Descreve o retorno quando a entrada é o DataFrame do ``cjpg``; com outra
    tabela, as colunas dela seguem por ``extra='allow'``, e as obrigatórias do
    ``cjpg`` podem faltar.
    """

    caminho_sentenca: str | None = None
    motivo_falha: str | None = None


class ConsultaPorCnjEsaj(CnjInputBase, RetomadaMixin):
    """``id_cnj`` e ``retomada`` da consulta processual do eSAJ (``cpopg`` e, no TJSP, ``cposg``).

    ``id_cnj`` é um número CNJ ou qualquer coleção deles (lista, tupla, a coluna
    de um DataFrame), guardada como lista (:data:`~juscraper.schemas.IdCnjDoLote`).
    O número solto inválido levanta ``ValidationError``. Os itens da coleção não
    são conferidos aqui: o número inválido, ou que não é texto (a célula
    vazia), vira a linha ``entrada_invalida`` do lote, sem pedido, e os demais
    seguem. A tabela inteira, um dicionário ou ``bytes`` (que se percorreriam
    pelos nomes das colunas, pelas chaves ou pelos bytes) e o valor que não é
    número nem coleção levantam ``TypeError``.
    """


class InputCPOPGDownloadEsaj(ConsultaPorCnjEsaj):
    """Accepted input for ``cpopg_download`` do eSAJ (:class:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper`).

    ``download_pecas`` exige ``baixar_movimentacoes``: os documentos vêm das
    movimentações. ``diretorio`` não entra aqui: no ``_download`` ele só
    troca a pasta do download.
    """

    baixar_movimentacoes: bool = True
    download_pecas: bool = False

    @model_validator(mode="after")
    def _pecas_vem_das_movimentacoes(self) -> Self:
        if self.download_pecas and not self.baixar_movimentacoes:
            raise ValueError(
                "download_pecas=True exige baixar_movimentacoes=True: os documentos vêm das movimentações."
            )
        return self


class InputCPOPGEsaj(InputCPOPGDownloadEsaj, DownloadPecasMixin):
    """Accepted input for ``cpopg`` do eSAJ (:class:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper`).

    Além das regras de :class:`InputCPOPGDownloadEsaj`, ``download_pecas`` e
    ``diretorio`` andam juntos: o ``cpopg`` apaga ao terminar a pasta em que
    baixou, e os PDFs só ficam no ``diretorio``. O validador sobrescreve o de
    :class:`~juscraper.schemas.DownloadPecasMixin`, que só avisaria do
    ``diretorio`` sem ``download_pecas``.
    """

    @model_validator(mode="after")
    def _diretorio_com_download_pecas(self, info: ValidationInfo) -> Self:  # noqa: ARG002 - assinatura do validador sobrescrito
        if self.download_pecas != (self.diretorio is not None):
            raise ValueError(
                "download_pecas=True exige diretorio, e diretorio so vale com download_pecas=True: "
                "cpopg apaga ao terminar a pasta em que baixou."
            )
        return self


class OutputCPOPGEsaj(OutputCnjConsultaBase):
    """Colunas observaveis em uma linha do DataFrame de ``cpopg`` do eSAJ.

    ``cpopg`` retorna um dicionário de 8 DataFrames (``basicos``, ``partes``,
    ``movimentacoes``, ``peticoes_diversas``, ``audiencias``,
    ``historico_classes``, ``incidentes`` e ``delegacia``) — este schema captura
    a coluna minima compartilhada (``id_cnj``, herdada). Campos especificos de
    cada frame fluem via ``extra='allow'``; as colunas de cada um estão no
    ``Returns`` de :meth:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper.cpopg`.
    A coluna ``data`` das tabelas e ``data_distribuicao`` vêm em texto e vazias
    quando o eSAJ grava a data que falta como 30/12/1899
    (``_esaj.parse.DATA_AUSENTE``).
    """
