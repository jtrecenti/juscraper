"""Schemas da busca de decisões, do PDF dos acórdãos e das peças do STF."""
from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, ClassVar, Literal, Self

from pydantic import ConfigDict, Field, StrictBool, field_validator, model_validator

from ...common.identidade import ImpressaoNaIdentidade
from ...common.opcoes import PELO_NOME_DA_OPCAO, Opcao, Opcoes
from ...common.texto import palavras
from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    EntradaEstrita,
    NomeOuLista,
    NoneUsaOPadrao,
    OutputCJSGBase,
    PaginasMixin,
    RetomadaMixin,
    SaidaAberta,
    TabelaDeEntrada,
    TamanhoPagina,
)
from ...schemas.lote import IdsDoLote, OutputBaixarAcordaosBase, Recusa
from ...schemas.mixins import OutputDataPublicacaoMixin, OutputRelatoriaMixin

MAX_TAMANHO_PAGINA = 250
"""Acima disso a API responde 403 "Excedido o limite de 250 documentos por consulta"."""

# A faceta de classe da busca por tudo, em 25/12/2026 (``collection/classes.json`` dos samples). A ``re``, de um
# acórdão só, é grafia do índice: ``classe="RE"`` traz as duas.
_SIGLAS = """
    AC ACi ACO ACr AD ADC ADI ADIML ADO ADPF AGSB AI AImp AO AOE AORCPR AP AR ARE ARv AS CA CC CJ Cm CP CR CT Den
    EEAG EI EL EP ER ES EV Ext EXTRPR HC HD IF InF Inq Int IP LS MI MS PA PADM PAv PC Pet PETA PPE PSV PtJ QC RAL
    RC Rcl RE re REL RHC RHD RLS RMI RMS RNE Rp RvC SA SE SEC SIRDR SL SS SSPR STA STP TPA
"""

CLASSES = Opcoes(
    [Opcao(sigla, sigla) for sigla in _SIGLAS.split()],
    rotulo="STF",
    filtro="classe",
    onde="entre as siglas que o portal tinha em 25/12/2026",
    dica="Passe a sigla, e não o nome por extenso.",
)
"""As classes do STF com as maiúsculas que ele exige na busca de jurisprudência e no portal de processos."""


class _InputFiltrosSTF(DataJulgamentoMixin, DataPublicacaoMixin):
    """Filtros comuns às buscas do STF. É o que :meth:`STFScraper.contar_decisoes`, que conta as duas bases, aceita."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d%m%Y"  # as datas vão à API em ``ddMMyyyy``

    # Sem termo, a busca vai com ``"*"``, que traz tudo o que os filtros selecionam.
    pesquisa: NoneUsaOPadrao[str] = "*"
    classe: NomeOuLista = Field(
        default=None, description=f"Siglas das classes, como ``Rcl``, {PELO_NOME_DA_OPCAO}."
    )
    buscar_em: BuscarEm = Field(
        default="ementa",
        description="``ementa`` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), "
        "sem o inteiro teor; ``inteiro_teor`` soma o inteiro teor, que o STF só tem, em regra, dos acórdãos "
        "julgados de 2012 em diante.",
    )

    model_config = ConfigDict(extra="forbid")

    @field_validator("classe")
    @classmethod
    def _siglas_do_portal(cls, valor: list[str] | None) -> list[str] | None:
        return None if valor is None else CLASSES.valores(valor)


class _InputBaseSTF(_InputFiltrosSTF):
    """Filtros de :meth:`STFScraper.listar_decisoes` e :meth:`STFScraper.listar_facetas`, que veem uma base por vez."""

    base: Literal["acordaos", "decisoes"] = Field(default="acordaos", description="``decisoes`` são as monocráticas.")


class InputListarDecisoesSTF(PaginasMixin, RetomadaMixin, _InputBaseSTF):
    """Filtros de :meth:`STFScraper.listar_decisoes`."""

    tamanho_pagina: TamanhoPagina = Field(
        default=MAX_TAMANHO_PAGINA, le=MAX_TAMANHO_PAGINA, description="O máximo é o limite da API."
    )
    incluir_inteiro_teor: StrictBool = Field(
        default=True,
        description="Traz o texto inteiro de cada acórdão na coluna ``inteiro_teor``. ``False`` o deixa de fora, com "
        "os mesmos pedidos e respostas cerca de seis vezes menores. Não muda nada com ``base='decisoes'``: o texto "
        "das monocráticas já vem em ``decisao_texto``.",
    )

    @model_validator(mode="after")
    def _inteiro_teor_so_dos_acordaos(self) -> Self:
        # O valor sem efeito não pode separar as pastas de ``retomada`` das monocráticas.
        if self.base != "acordaos":
            self.incluir_inteiro_teor = False
        return self


class InputContarDecisoesSTF(_InputFiltrosSTF):
    """Filtros de :meth:`STFScraper.contar_decisoes`: os da listagem, sem ``base``, paginação nem ``retomada``."""


class InputListarFacetasSTF(_InputBaseSTF):
    """Filtros de :meth:`STFScraper.listar_facetas`: os da listagem, sem paginação nem ``retomada``."""


class OutputListarDecisoesSTF(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`STFScraper.listar_decisoes`, mais o resto do ``_source`` da API (``extra="allow"``)."""

    classe: str | None = None
    base: str | None = None
    decisao_texto: str | None = None
    inteiro_teor: str | None = None
    inteiro_teor_url: str | None = None
    # A decisão da linha e as da lista "no mesmo sentido", que o portal não mostra em linha própria.
    n_decisoes: int
    processos_mesmo_sentido: list[str]


class InputBaixarAcordaosSTF(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`STFScraper.baixar_acordaos`."""

    decisoes: TabelaDeEntrada


class OutputBaixarAcordaosSTF(OutputBaixarAcordaosBase, OutputListarDecisoesSTF):
    """Colunas de :meth:`STFScraper.baixar_acordaos`: as do :class:`OutputListarDecisoesSTF`, o PDF e a falha."""


class OutputListarFacetasSTF(SaidaAberta):
    """Colunas de :meth:`STFScraper.listar_facetas`."""

    faceta: str
    valor: str | None = None
    n: int


def _dica_do_incidente_solto(valor: object) -> str:
    """A saída para o incidente passado como número, sem lista."""
    return f'; passe como texto ("{valor}") ou numa lista' if isinstance(valor, int) else ""


class InputListarPecasSTF(RetomadaMixin):
    """Filtros de :meth:`STFScraper.listar_pecas`."""

    # Os itens não são conferidos aqui: o que não é processo vira linha ``entrada_invalida``, sem pedido.
    processos: Annotated[
        list[Any],
        IdsDoLote(
            str | int | None,
            recusa=Recusa(
                "processos deve ser um processo (classe e número, ou o incidente) ou uma coleção deles",
                coluna="processo",
                dica=_dica_do_incidente_solto,
            ),
        ),
        ImpressaoNaIdentidade(),
    ]


class OutputListarPecasSTF(SaidaAberta):
    """Colunas de :meth:`STFScraper.listar_pecas`."""

    processo: str | None = None
    incidente: str | None = None
    grupo: str | None = None
    titulo: str | None = None
    situacao: Literal["disponivel", "excluida", "indisponivel"] | None = None
    id_peca: str | None = None
    url_peca: str | None = None
    motivo_falha: str | None = None


class InputBaixarPecasSTF(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`STFScraper.baixar_pecas`."""

    pecas: TabelaDeEntrada


class OutputBaixarPecasSTF(OutputListarPecasSTF):
    """Colunas de :meth:`STFScraper.baixar_pecas`: as do :class:`OutputListarPecasSTF` e o PDF."""

    caminho_peca: str | None = None


class InputListarEstatisticasSTF(EntradaEstrita):
    """Filtros de :meth:`STFScraper.listar_estatisticas`."""

    serie: Literal["movimento", "classes", "controle_concentrado"] = Field(
        default="movimento",
        description="``movimento`` é o total do tribunal por ano; ``classes``, o de cada classe; "
        "``controle_concentrado``, o das ADI, ADC, ADO e ADPF.",
    )


class OutputListarEstatisticasSTF(SaidaAberta):
    """Colunas de :meth:`STFScraper.listar_estatisticas`."""

    ano: int
    indicador: str
    classe: str | None = None
    resultado: str | None = None
    n: int
    ano_em_curso: bool


class InputListarNoticiasSTF(PaginasMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros de :meth:`STFScraper.listar_noticias`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"
    PISO_DA_DATA: ClassVar[date] = date(2001, 1, 22)  # a primeira notícia do portal

    pesquisa: NoneUsaOPadrao[str] = Field(
        default="",
        description="Palavras inteiras e seguidas, no título, no resumo ou no texto, sem diferença de acento, caixa "
        "nem pontuação.",
    )

    model_config = ConfigDict(extra="forbid")

    @field_validator("pesquisa")
    @classmethod
    def _com_letra_ou_numero(cls, valor: str) -> str:
        if valor and not palavras(valor):
            raise ValueError("pesquisa precisa de alguma letra ou número; None traz todas as notícias do período")
        return valor


class OutputListarNoticiasSTF(SaidaAberta):
    """Colunas de :meth:`STFScraper.listar_noticias`."""

    id_noticia: int
    data_publicacao: date | None = None
    data_hora_publicacao: datetime | None = None
    titulo: str
    resumo: str | None = None
    texto: str | None = None
    url: str


class InputListarInformativosSTF(EntradaEstrita):
    """Filtros de :meth:`STFScraper.listar_informativos`: nenhum, porque a planilha vem inteira."""


class OutputListarInformativosSTF(SaidaAberta):
    """Colunas de :meth:`STFScraper.listar_informativos`; a que o STF acrescentar à planilha sai com o nome dele."""

    informativo: int
    processo: str
    classe: str
    numero: int
    incidente_julgamento: str | None = None
    uf: str | None = None
    observacao: str | None = None
    data_julgamento: date | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    orgao_julgador: str | None = None
    tipo_julgamento: str | None = None
    situacao_julgamento: str | None = None
    titulo: str | None = None
    tese: str | None = None
    resumo: str | None = None
    noticia: str | None = None
    ramo_direito: str | None = None
    materia: str | None = None
    repercussao_geral: str | None = None
    tema_repercussao_geral: int | None = None
    legislacao: str | None = None
    ods: str | None = None
    covid_19: str | None = None
    noticia_completa: str | None = None
