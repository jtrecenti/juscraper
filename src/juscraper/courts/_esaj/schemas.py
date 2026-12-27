"""Schemas pydantic do eSAJ: ``cjsg`` (TJAC/TJAL/TJAM/TJCE/TJMS), ``cjpg`` (TJSP/TJMS), ``cpopg``, ``cposg`` e lotes.

O ``cjsg`` do TJSP diverge (sem ``data_publicacao_*``, e com ``baixar_sg`` como nome
antigo da instância, em vez de ``origem``) e tem schema próprio em
``juscraper.courts.tjsp.schemas``. Os schemas do ``cjpg`` servem a todo
tribunal construído sobre :class:`~juscraper.courts._esaj.cjpg.EsajCjpgScraper`.
Os de ``baixar_acordaos``, ``baixar_acordaos_por_processo`` e ``baixar_sentencas`` servem às bases de
:mod:`~juscraper.courts._esaj.acordao`, :mod:`~juscraper.courts._esaj.acordao_cjsg`
e :mod:`~juscraper.courts._esaj.sentenca`. Os do ``cpopg`` e do ``cposg`` servem a
:class:`~juscraper.courts._esaj.cposg.EsajCposgScraper` (os seis tribunais).
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Annotated, Any, ClassVar, Literal, Self

from pydantic import AfterValidator, BaseModel, Field, PrivateAttr, ValidationInfo, model_validator

from ...common.avisos import avisar
from ...common.cnj import clean_cnj
from ...schemas import (
    AutoChunkMixin,
    CnjInputBase,
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    DownloadPecasMixin,
    IdFiltro,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SaidaAberta,
    SearchBase,
    TabelaDeEntrada,
)
from ...schemas.cjsg import (
    Instancia,
    InstanciasMixin,
    OutputCJPGBase,
    OutputCJSGBase,
    TipoDaDecisao,
    exigir_algum_criterio,
)
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase
from ...schemas.types import REGRA_DA_DATA, DataConvertida

# Os defaults e as pausas do cjpg moram aqui, no schema que os confere e descreve; o download os importa daqui.
TipoDecisao = Literal["acordao", "monocratica"]
"""As duas abas da jurisprudência de 2º grau do eSAJ."""

MAX_PASSADAS = 3
"""Passadas pela busca, contando a primeira, por padrão (``max_passadas``).

Na medição de #1089, uma de três perdeu decisões.
"""

TENTATIVAS_NO_ZERO = 5
"""Máximo de consultas à busca que volta sem resultados, contando a primeira, por padrão (``tentativas_no_zero``).

O número e as pausas crescentes de 30 s são do pacote ``tjsp``, de José de
Jesus Filho. As consultas depois da segunda só saem enquanto o zero vem
demorado (:data:`ZERO_DEMORADO`), a marca do zero falso medido (#1468).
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


def _so_ids(ids: str | None, info: ValidationInfo) -> str | None:
    """Recusa o que não tem a forma de um id do eSAJ, como o nome da opção.

    Medido em 26/12/2026: no ``cjsg`` do TJAC, "dano moral" em junho de 2025
    trazia as mesmas 417 decisões sem filtro e com o nome no lugar do id da
    classe, do assunto, do órgão ou da comarca, sem erro; com o do relator ou
    do juiz prolator, e com o da classe, do assunto ou do magistrado no ``cjpg``
    do TJMS, zero. Os 36 mil ids das listas do TJAC, do TJSP e do TJMS são só
    números, ligados por hífen quando são vários.
    """
    if fora := [id_ for id_ in (ids or "").split(",") if id_ and not _ID_DO_ESAJ.fullmatch(id_)]:
        raise ValueError(
            f"o eSAJ filtra {info.field_name} pelo id, e não pelo nome (recebido {fora}): use a coluna id de "
            f"{_LISTA_DOS_IDS[info.field_name or '']}"
        )
    return ids


_ID_DO_ESAJ = re.compile(r"\d+(-\d+)*", re.ASCII)
#: O método que lista os ids de cada filtro.
_LISTA_DOS_IDS = {
    "classe": 'listar_classes() (no cjpg, listar_classes(grau="1"))',
    "assunto": 'listar_assuntos() (no cjpg, listar_assuntos(grau="1"))',
    "relator": 'listar_relatores() (no cjpg, listar_relatores(grau="1"))',
    "comarca": "listar_comarcas()",
    "orgao_julgador": "listar_orgaos()",
    "juiz_prolator": "listar_juizes_prolatores()",
    "vara": "listar_varas()",
}
_IdDoEsaj = Annotated[IdFiltro, AfterValidator(_so_ids)]


class FiltrosComunsEsajMixin(BaseModel):
    """Filtros que o ``cjsg`` e o ``cjpg`` do eSAJ declaram iguais: ``classe``, ``assunto`` e ``relator``."""

    # Ids de :data:`IdFiltro`; a lista de cada um vem de
    # :mod:`~juscraper.courts._esaj.pessoas` e das árvores do eSAJ.

    classe: _IdDoEsaj = Field(
        default=None, description="A coluna ``id`` de ``listar_classes()``; com lista, as de qualquer uma."
    )
    assunto: _IdDoEsaj = Field(
        default=None, description="A coluna ``id`` de ``listar_assuntos()``; com lista, os de qualquer um."
    )
    relator: _IdDoEsaj = Field(
        default=None, description="A coluna ``id`` de ``listar_relatores()``; com lista, as decisões de qualquer um."
    )


# Os filtros vêm por mixins, e a soma passa de ``max-parents`` sem ser hierarquia funda.
class InputCJSGEsajBase(  # pylint: disable=too-many-ancestors
    SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin, FiltrosComunsEsajMixin,
    InstanciasMixin,
):
    """Filtros do ``cjsg`` comuns ao eSAJ, que o código compartilhado lê; base do schema de cada tribunal."""

    NOME_ANTIGO: ClassVar[tuple[str, dict[Any, str]]]
    """O parâmetro deprecado da instância (``origem`` ou ``baixar_sg``) e o que cada valor dele desliga."""

    # Ao vivo em 22/12/2026, nos seis eSAJ, as duas buscas dão totais e decisões diferentes.
    tipo_decisao: TipoDecisao = Field(
        default="acordao", description='``"acordao"``, os acórdãos; ``"monocratica"``, as decisões monocráticas.'
    )
    ementa: str | None = Field(default=None, description="Termo exigido na ementa.")
    # Vai em ``dados.nuProcOrigem``. Conferido ao vivo em 22/12/2026 no TJAC, TJAL, TJCE e TJMS, inclusive com o
    # número de um agravo (2º grau).
    numero_recurso: str | None = Field(
        default=None, description="Número do recurso (a coluna ``processo``), com ou sem máscara."
    )
    comarca: _IdDoEsaj = Field(
        default=None, description="A coluna ``id`` de ``listar_comarcas()``; com lista, as de qualquer uma."
    )
    orgao_julgador: _IdDoEsaj = Field(
        default=None, description="A coluna ``id`` de ``listar_orgaos()``; com lista, os de qualquer um."
    )
    juiz_prolator: _IdDoEsaj = Field(
        default=None,
        description="Juiz de primeiro grau que deu a decisão recorrida: a coluna ``id`` de "
        "``listar_juizes_prolatores()``; com lista, as de qualquer um.",
    )

    @model_validator(mode="after")
    def _ler_nome_antigo(self) -> Self:
        nome, desligar = self.NOME_ANTIGO
        if (valor := getattr(self, nome)) is not None:
            self.ler_nome_antigo(nome, valor, desligar[valor])
        return self


# Como a base: os filtros vêm por mixins.
class InputCJSGEsajPuro(InputCJSGEsajBase, DataPublicacaoMixin):  # pylint: disable=too-many-ancestors
    """Filtros de :meth:`EsajSearchScraper.cjsg` no TJAC, TJAL, TJAM, TJCE e TJMS."""

    NOME_ANTIGO: ClassVar = ("origem", {"T": "turmas_recursais", "R": "segundo_grau"})

    origem: Literal["T", "R"] | None = Field(
        default=None,
        exclude=True,
        description='Deprecado, sai na 0.9.0: ``"T"`` é ``turmas_recursais=False``, e ``"R"``, ``segundo_grau=False``.',
    )


class OutputCJSGEsajBase(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas do ``cjsg`` comuns ao eSAJ, que o parser compartilhado entrega em todo tribunal."""

    cd_acordao: str | None = None
    # ``"0"`` nas decisões do tribunal; nas do Colégio Recursal, o código do foro dele (``"9000"``, ``"9061"``).
    cd_foro: str | None = None
    # Pelo ``cd_foro`` da linha.
    instancia: Instancia | None = None
    # Rótulos do HTML de resultado: "Classe/Assunto:" e "Comarca:"; "Relator(a):" sai em ``relator``.
    classe_assunto: str | None = None
    # O ``classe_assunto`` separado, pela lista de classes do portal (#12, #1466); algumas páginas do TJSP e do
    # TJMS trazem o rótulo "Classe:" sozinho, em vez de "Classe/Assunto:", e só ``classe``.
    classe: str | None = None
    assunto: str | None = None
    comarca: str | None = None
    # A aba da página de resultados, o filtro ``tipo_decisao`` da busca.
    tipo_decisao: TipoDaDecisao | None = None


class OutputCJSGEsaj(OutputCJSGEsajBase):
    """Colunas de :meth:`EsajSearchScraper.cjsg` no TJAC, TJAL, TJAM, TJCE e TJMS."""


DataDoCjpg = Annotated[
    DataConvertida,
    Field(
        description="Data da disponibilização da sentença (a coluna ``data_disponibilizacao``), que pode vir dias "
        f"depois da data em que ela foi dada. {REGRA_DA_DATA}"
    ),
]
"""O filtro de data do ``cjpg`` do eSAJ: o campo "Data" da busca, que é o da disponibilização (#1469)."""


class InputCJPGEsaj(
    SearchBase, AutoChunkMixin, CountOnlyMixin, RetomadaMixin, FiltrosComunsEsajMixin,
):
    """Filtros de :meth:`EsajCjpgScraper.cjpg` (TJSP e TJMS)."""

    FILTRO_DE_DATA: ClassVar[str] = "data_disponibilizacao"

    pesquisa: str = ""  # o eSAJ busca só pelos filtros, sem termo
    data_disponibilizacao_inicio: DataDoCjpg = None
    data_disponibilizacao_fim: DataDoCjpg = None
    classe: _IdDoEsaj = Field(
        default=None, description='A coluna ``id`` de ``listar_classes(grau="1")``; com lista, as de qualquer uma.'
    )
    assunto: _IdDoEsaj = Field(
        default=None, description='A coluna ``id`` de ``listar_assuntos(grau="1")``; com lista, os de qualquer um.'
    )
    relator: _IdDoEsaj = Field(
        default=None,
        description='Magistrado que deu a sentença: a coluna ``id`` de ``listar_relatores(grau="1")``; com lista, as '
        "decisões de qualquer um.",
    )
    vara: _IdDoEsaj = Field(
        default=None,
        description='A coluna ``id`` de ``listar_varas()`` (ex.: ``"1-1-1"``); com lista, as de qualquer uma.',
    )
    id_processo: str | None = Field(
        default=None, description="Número CNJ, com ou sem máscara: as decisões de um processo."
    )
    # Os dois ficam fora da busca guardada na pasta de ``retomada`` (``exclude``): não mudam o que a busca pede.
    # O teto de 10 poupa o portal: cada passada pede a busca inteira de novo.
    max_passadas: Annotated[
        int,
        Field(
            ge=1,
            le=10,
            exclude=True,
            description="O portal embaralha as decisões entre as páginas, e uma passada pode perder "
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
            description="Máximo de consultas à busca que volta sem resultados, contando a primeira. A segunda "
            f"confirma o zero; as seguintes só saem enquanto ele demora {ZERO_DEMORADO:g} s ou mais, com pausas "
            f"crescentes ({PAUSA_ANTES_DE_CONFIRMAR_ZERO:g} s, depois {PAUSA_DO_ZERO:g}, {2 * PAUSA_DO_ZERO:g}, "
            f"{3 * PAUSA_DO_ZERO:g} s), depois de um aviso (``BuscaVaziaRepetidaWarning``); se o último zero ainda "
            "é demorado (o tempo estourado do portal), emite ``UserWarning``. ``1`` desliga a confirmação do zero.",
        ),
    ] = TENTATIVAS_NO_ZERO
    # Lista, e não ``bool``: as janelas da busca dividida são cópias rasas (``model_copy``) e a dividem.
    _buscas_vazias: list[bool] = PrivateAttr(default_factory=list)

    def primeira_busca_vazia(self) -> bool:
        """``True`` só na primeira vez em cada chamada pública, com uma janela ou várias."""
        self._buscas_vazias.append(True)
        return len(self._buscas_vazias) == 1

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
            data_disponibilizacao_inicio=self.data_disponibilizacao_inicio,
            data_disponibilizacao_fim=self.data_disponibilizacao_fim,
        )


class OutputCJPGEsaj(OutputCJPGBase):
    """Colunas de :meth:`EsajCjpgScraper.cjpg` (TJSP e TJMS); ``orgao_julgador`` é a vara, rótulo "Vara:" (#12)."""

    # Rótulos da tabela de cada processo, como saem de ``_extrair_dados_processo``. O portal não dá a data
    # da sentença: a disponibilização pode vir dias depois dela (#1373), e ``data_julgamento`` fica vazia.
    comarca: str | None = None
    foro: str | None = None
    data_disponibilizacao: date | None = None
    cd_processo: str | None = None
    cd_foro: str | None = None
    nm_alias: str | None = None
    cd_documento: str | None = None


class InputBaixarAcordaosEsaj(InputBaixarDoCjsgBase):
    """Filtros de :meth:`EsajAcordaoCjsgScraper.baixar_acordaos` e :meth:`baixar_acordaos_por_processo`."""


class OutputBaixarAcordaosEsaj(OutputBaixarAcordaosBase, OutputCJSGEsaj):
    """Colunas de :meth:`EsajAcordaoCjsgScraper.baixar_acordaos` e :meth:`baixar_acordaos_por_processo`."""


class InputBaixarSentencasEsaj(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`EsajSentencaScraper.baixar_sentencas` (TJSP e TJMS)."""

    cjpg: TabelaDeEntrada


class OutputBaixarSentencasEsaj(OutputCJPGEsaj):
    """Colunas de :meth:`EsajSentencaScraper.baixar_sentencas`: as do ``cjpg``, o caminho do PDF e o motivo da falha."""

    caminho_sentenca: str | None = None
    motivo_falha: str | None = None


class ConsultaPorCnjEsaj(CnjInputBase, RetomadaMixin):
    """Filtros ``id_cnj`` e ``retomada`` da consulta processual do eSAJ (``cpopg`` e ``cposg``)."""

    # ``id_cnj`` é um número CNJ ou qualquer coleção deles (lista, tupla, a
    # coluna de um DataFrame), guardada como lista
    # (:data:`~juscraper.schemas.IdCnjDoLote`). O número solto inválido levanta
    # ``ValidationError``. Os itens da coleção não são conferidos aqui: o número
    # inválido, ou que não é texto (a célula vazia), vira a linha
    # ``entrada_invalida`` do lote, sem pedido, e os demais seguem. A tabela
    # inteira, um dicionário ou ``bytes`` (que se percorreriam pelos nomes das
    # colunas, pelas chaves ou pelos bytes) e o valor que não é número nem
    # coleção levantam ``TypeError``.


class InputCPOPGDownloadEsaj(ConsultaPorCnjEsaj):
    """Filtros de :meth:`EsajCpopgScraper.cpopg_download`."""

    # Sem ``diretorio``: no ``cpopg_download`` ele só troca a pasta, e o método o recebe à parte.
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
    """Filtros de :meth:`EsajCpopgScraper.cpopg`."""

    # Sobrescreve o validador de ``DownloadPecasMixin``, que só avisaria do ``diretorio`` sem ``download_pecas``:
    # aqui os dois andam juntos, porque o ``cpopg`` apaga ao terminar a pasta em que baixou.
    @model_validator(mode="after")
    def _diretorio_com_download_pecas(self, _info: ValidationInfo) -> Self:
        if self.download_pecas != (self.diretorio is not None):
            raise ValueError(
                "download_pecas=True exige diretorio, e diretorio so vale com download_pecas=True: "
                "cpopg apaga ao terminar a pasta em que baixou."
            )
        return self


class OutputCPOPGEsaj(SaidaAberta):
    """Colunas de :meth:`EsajCpopgScraper.cpopg`: as que identificam o processo; as demais estão no ``Returns`` dele."""

    id_cnj: str | None = None
    cd_processo: str | None = None
    processo: str | None  # None na linha entrada_invalida da célula vazia


class InputCPOSGEsaj(ConsultaPorCnjEsaj):
    """Filtros de :meth:`EsajCposgScraper.cposg` e :meth:`EsajCposgScraper.cposg_download`."""


class OutputCPOSGEsaj(SaidaAberta):
    """Colunas de :meth:`EsajCposgScraper.cposg`: as que identificam o processo; as demais estão no ``Returns`` dele."""

    id_cnj: str | None = None
    cd_processo: str | None = None
    processo: str | None  # None na linha entrada_invalida da célula vazia
