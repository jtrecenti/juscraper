"""Mixins compartilhados, extraídos por evidência (refs #93).

A promoção para este módulo obedece à regra de generalização sob demanda do
#84: só vira mixin o conjunto de campos que dois ou mais tribunais usam com o
mesmo significado.

Atual:

- :class:`PaginasMixin` — contrato único de ``paginas``
  (``int | list[int] | range | None``), usado por :class:`SearchBase` (``cjsg``
  e ``cjpg`` de todos os tribunais) e por :class:`InputListarProcessosDataJud`.
  O DataJud não tem ``pesquisa``, então herda direto o mixin, em vez de
  :class:`SearchBase`.
- :class:`DataJulgamentoMixin` — filtro de entrada (~13 tribunais).
- :class:`DataPublicacaoMixin` — filtro de entrada (~11 tribunais).
- :class:`AutoChunkMixin` — opção de entrada (família eSAJ, ``cjsg`` e ``cjpg``).
- :class:`CountOnlyMixin` — opção de entrada que muda o tipo de retorno para
  ``int`` (``cjsg`` da família eSAJ e ``cjpg`` do TJSP). Refs #92.
- :class:`RetomadaMixin` — pasta ``retomada`` da coleta retomável (métodos
  cujo download passa pelo laço de páginas comum ou pela divisão por data).
- :class:`DiretorioMixin` — pasta ``diretorio`` dos downloads em lote.
- :class:`DownloadPecasMixin` — ``download_pecas`` e ``diretorio`` dos métodos
  compostos que baixam peças (``cpopg``/``cposg`` do PJe, TRF5, TJPE e o
  ``cpopg`` do TJSP), com a regra entre os dois.
- :class:`OutputRelatoriaMixin` — colunas de saída (10 ou mais parsers de
  ``cjsg``).
- :class:`OutputDataPublicacaoMixin` — coluna de saída (9 ou mais parsers).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationInfo, field_validator, model_validator

from ..common.avisos import avisar
from ..common.selecao import selecao_de_paginas
from .types import DataConvertida, InteiroSemBool, PaginasNormalizadas

_ESTRITA = ConfigDict(extra="forbid", arbitrary_types_allowed=True)  # ``range`` e ``DataFrame``


class EntradaEstrita(BaseModel):
    """Entrada de método público: recusa o parâmetro que o schema não declara."""

    # ``PaginasMixin`` e ``RetomadaMixin`` a repetem: herdá-la passaria do limite de ancestrais do pylint.
    model_config = _ESTRITA


class SaidaAberta(BaseModel):
    """Saída cujas colunas fora das declaradas passam como vieram da fonte."""

    model_config = ConfigDict(extra="allow")


class PaginasMixin(BaseModel):
    """Filtro ``paginas``, com o contrato único de todos os raspadores (refs #118)."""

    # ``paginas`` é 1-based em todos os raspadores: ``paginas=3`` equivale a
    # ``range(1, 4)`` e baixa as páginas 1, 2 e 3; ``paginas=0`` é inválido.
    # ``None`` (o padrão) é "todas as páginas": o raspador consulta o backend
    # para descobrir o total. O schema aceita as quatro formas da API pública;
    # o raspador lê :attr:`paginas_normalizadas`, que já vem sem o ``int``.
    #
    # Schema concreto não redeclara ``paginas``: a divergência por tribunal é
    # bug a corrigir, e não particularidade a documentar.
    # ``range`` precisa preceder ``list``: o pydantic tenta as variantes da
    # union em ordem e percorreria todo o range ao testa-lo como ``list[int]``.
    # ``InteiroSemBool``: sem ele o pydantic coage ``True`` para a pagina 1.
    paginas: InteiroSemBool | range | list[InteiroSemBool] | None = None

    model_config = _ESTRITA

    @property
    def paginas_normalizadas(self) -> PaginasNormalizadas:
        """``paginas`` como :class:`~juscraper.utils.pagination.Paginas`; o ``int`` ``n`` vale ``range(1, n + 1)``.

        E o que o raspador le depois da validacao, e so pelos helpers de
        ``juscraper.utils.pagination``: o tipo e opaco (sem laco, ``len`` nem
        indice). ``paginas`` continua devolvendo o valor como validado
        (inclusive ``int``) para quem usa o schema direto; como propriedade,
        isto nao entra na validacao, no ``model_dump()`` nem no
        ``model_json_schema()``.
        """
        return selecao_de_paginas(self.paginas)

    @field_validator("paginas")
    @classmethod
    def _validate_paginas(
        cls,
        paginas: int | range | list[int] | None,
    ) -> int | range | list[int] | None:
        if paginas is None:
            return paginas
        if isinstance(paginas, int):
            if paginas <= 0:
                raise ValueError("'paginas' deve ser um inteiro positivo.")
            return paginas
        if isinstance(paginas, range):
            if not paginas:
                raise ValueError("'paginas' não pode ser uma seleção vazia.")
            if paginas.step <= 0:
                raise ValueError("'paginas' não aceita range descendente.")
            if paginas.start <= 0:
                raise ValueError("'paginas' aceita somente páginas 1-based positivas.")
            return paginas
        if not paginas:
            raise ValueError("'paginas' não pode ser uma seleção vazia.")
        if any(pagina <= 0 for pagina in paginas):
            raise ValueError("'paginas' aceita somente páginas 1-based positivas.")
        return paginas


class DataJulgamentoMixin(BaseModel):
    """Filtro do intervalo de data de julgamento."""

    # O tribunal que não filtra pela data de julgamento não herda este mixin:
    # o ``extra="forbid"`` da classe concreta recusa ``data_julgamento_*`` e
    # diz a quem usa que a busca não aceita o filtro.
    #
    # O campo guarda a data já convertida para ``BACKEND_DATE_FORMAT``
    # (:data:`DataConvertida`), e o método público aceita também ``date`` e
    # ``datetime``: o pipeline de entrada do raspador converte antes do
    # pydantic, com :func:`~juscraper.common.datas.coerce_brazilian_date` (via
    # :func:`~juscraper.utils.params.apply_input_pipeline_search` na maioria
    # dos tribunais).
    data_julgamento_inicio: DataConvertida = None
    data_julgamento_fim: DataConvertida = None


class DataPublicacaoMixin(BaseModel):
    """Filtro do intervalo de data de publicação."""

    # Como em :class:`DataJulgamentoMixin`: o tribunal que não filtra pela data
    # de publicação não herda este mixin, e o campo é :data:`DataConvertida`.
    data_publicacao_inicio: DataConvertida = None
    data_publicacao_fim: DataConvertida = None


class UmaDataSoMixin(DataJulgamentoMixin, DataPublicacaoMixin):
    """Filtros de data do portal que tem um intervalo só e um seletor de qual data ele filtra."""

    # O formulário do TJRR ("Procedimento") e o do TRF3 (``data_tipo``) mandam um
    # par de datas e dizem se ele vale para o julgamento ou para a publicação;
    # ``data_julgamento_*`` e ``data_publicacao_*`` juntos levantam
    # ``ValidationError``, com a mensagem :data:`MENSAGEM_UMA_DATA_SO`, antes de
    # qualquer pedido. O download manda o par informado (:meth:`por_publicacao`).
    # ``tests/test_filtros_pelo_nome_gates.py`` reprova cópia desta regra fora
    # daqui, e o teste de release (``tests/_helpers.py``) lê a herança para não
    # pedir as duas datas juntas.
    @model_validator(mode="after")
    def _uma_data_so(self) -> UmaDataSoMixin:
        if self.por_publicacao and (self.data_julgamento_inicio or self.data_julgamento_fim):
            raise ValueError(MENSAGEM_UMA_DATA_SO)
        return self

    @property
    def por_publicacao(self) -> bool:
        """Se o intervalo informado é o da publicação (``data_publicacao_*``)."""
        return bool(self.data_publicacao_inicio or self.data_publicacao_fim)


#: A recusa de :class:`UmaDataSoMixin`, a mesma em todo tribunal.
MENSAGEM_UMA_DATA_SO = (
    "o portal filtra um intervalo de datas só, do julgamento ou da publicação: "
    "passe data_julgamento_* ou data_publicacao_*, não os dois."
)


class AutoChunkMixin(BaseModel):
    """Filtro ``auto_chunk``, do método com teto de janela ou de resultados (issue #130)."""

    # Com ``True`` (o padrão), o intervalo ``data_julgamento_*`` acima do teto
    # do tribunal (eSAJ: 1 ano) vira janelas, que o raspador baixa, concatena e
    # deduplica. ``auto_chunk=False`` mantém o comportamento estrito
    # (``ValueError`` na janela longa), útil para validar a entrada antes de
    # submeter um job pesado.
    #
    # O tribunal que aceita qualquer intervalo não herda este mixin: o
    # ``extra='forbid'`` da classe concreta recusa o filtro, e quem usa entende
    # que a busca não tem teto a contornar. Herdam a família eSAJ (``cjsg`` no
    # TJSP, TJAC, TJAL, TJAM, TJCE e TJMS, ``cjpg`` no TJSP e no TJMS) e, com
    # outro teto, o ``cjsg`` do TJBA, TJMT, TJPA, TJPB e TJRO, o
    # ``listar_comunicacoes`` do ComunicaCNJ e o ``listar_decisoes`` do Falcão:
    # lá o portal corta a busca (ou a contagem) em 10.000 resultados, e
    # ``auto_chunk=True`` com ``paginas=None`` divide por data a busca que passa
    # disso (``juscraper.utils.divisao``); ``auto_chunk=False`` baixa
    # até o teto e avisa. O ``cjsg`` do TJPE também, com a contagem parada em
    # 10.000. O ``cjsg`` do TJMG também: o portal recusa a busca com mais de
    # cerca de 5.000 resultados ("muitos resultados"), que é dividida por data
    # de julgamento; com ``auto_chunk=False``, ela levanta ``ValueError``.
    #
    # Na família eSAJ, ``dividir_em_janelas`` (``courts/_esaj/janelas.py``)
    # tira ``auto_chunk`` dos kwargs antes da validação do schema, e a entrada
    # fica com o padrão (a identidade da pasta de ``retomada`` não muda com
    # ele); só o TJSP com ``fonte="eproc"`` ou ``"ambos"`` o lê do schema. Na
    # busca do eSAJ, o mixin não bloqueia nada: é documentação executável
    # (``tests/schemas/test_cjsg_schemas.py::TestAutoChunkMixin``) e rede de
    # segurança para o chamador interno que pule essa retirada. No TJBA, TJMG,
    # TJMT, TJPA, TJPB, TJRO, ComunicaCNJ e Falcão, o filtro passa pelo schema
    # e é lido dele.
    auto_chunk: bool = Field(
        default=True,
        description="Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; "
        "``False`` mantém a busca inteira, e o teto vale.",
    )


class RetomadaMixin(BaseModel):
    """Filtro ``retomada``, a pasta da coleta retomável."""

    # Cada página lida vai para a pasta (:mod:`juscraper.utils.pagination.retomada`).
    # Herdam este mixin os métodos cujo download passa pelo laço de páginas
    # comum ou pela divisão por data, o ``cjsg`` e o ``cjpg`` do eSAJ, que
    # gravam pelo mesmo motor, as buscas por cursor (o ``listar_processos`` do
    # DataJud e a ``pesquisa`` do PDPJ), o ``listar_decisoes`` do Falcão e o do
    # STF, todos no mesmo banco SQLite (``retomada.sqlite``).
    retomada: str | Path | None = Field(
        default=None,
        description="Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, "
        "a chamada baixa só o que falta.",
    )
    _fins_abertos: dict[str, str] = PrivateAttr(default_factory=dict)

    model_config = _ESTRITA

    @property
    def fins_abertos(self) -> dict[str, str]:
        """Os ``*_fim`` que o pipeline preencheu (a busca só com início), com o valor posto.

        A primeira sessão os grava no banco da pasta, e o pipeline das sessões
        seguintes os repõe no lugar de hoje: a retomada em outro dia repete
        a mesma busca.
        """
        return self._fins_abertos

    def registrar_fins_abertos(self, fins: dict[str, str]) -> None:
        """Chamado pelo pipeline de parâmetros com os ``*_fim`` que ele preencheu."""
        self._fins_abertos = dict(fins)


class DiretorioMixin(BaseModel):
    """Filtro ``diretorio``, a pasta onde o método grava o que baixa (PDFs, peças)."""

    # Texto ou :class:`~pathlib.Path`, como ``retomada``. Os schemas com o campo
    # o herdam daqui, e ``tests/schemas/test_diretorio_aceita_path.py`` (os
    # schemas) e ``test_diretorio_aceita_path_gates.py`` (os métodos públicos)
    # conferem que nenhum volta a declarar ``diretorio`` sem ``Path``.
    diretorio: str | Path | None = None


class DownloadPecasMixin(DiretorioMixin):
    """Filtros ``download_pecas`` e ``diretorio`` dos métodos compostos que baixam as peças do processo."""

    download_pecas: bool = False

    # ``diretorio`` sem ``download_pecas=True`` não baixa nada, e o pedido
    # sumiria em silêncio: o validador emite um ``UserWarning``. É aviso, e não
    # erro, porque a consulta segue e o resultado (os dados do processo)
    # continua usável. A mensagem começa pelo método público quando quem valida
    # o informa em ``context={"metodo": ...}``
    # (``schema.model_validate(..., context=...)``).
    #
    # O schema com regra mais estrita sobrescreve este validador com o mesmo
    # nome (o ``cpopg`` do TJSP, que apaga a pasta em que baixou, recusa as duas
    # metades soltas).
    @model_validator(mode="after")
    def _diretorio_com_download_pecas(self, info: ValidationInfo) -> DownloadPecasMixin:
        if self.diretorio is not None and not self.download_pecas:
            metodo = info.context.get("metodo") if isinstance(info.context, Mapping) else None
            prefixo = f"{metodo}: " if metodo else ""
            avisar(
                f"{prefixo}diretorio={self.diretorio!r} só tem efeito com download_pecas=True, "
                "e as peças não foram baixadas. Para baixá-las, passe download_pecas=True."
            )
        return self


class CountOnlyMixin(BaseModel):
    """Filtro ``count_only``, que conta os resultados antes de baixar (issue #92)."""

    # Com ``True``, o método público (``cjsg``/``cjpg``):
    #
    # - faz uma chamada de rede só por janela (o POST inicial e um GET no
    #   ``cjsg`` do eSAJ; um GET no ``cjpg``);
    # - lê ``n_results`` do HTML com ``cjsg_n_results``/``cjpg_n_results``;
    # - devolve ``int`` em vez de ``pd.DataFrame``;
    # - não grava HTML em disco nem lê o conteúdo.
    #
    # Várias janelas: com ``auto_chunk=True`` e o intervalo ``data_julgamento_*``
    # acima do teto do tribunal (eSAJ: 1 ano), o método percorre as janelas
    # disjuntas (:func:`juscraper.common.datas.iter_date_windows`) e soma as
    # contagens, sem deduplicar por ``cd_acordao``/``cd_documento``. Serve para
    # estimar o tempo da coleta; pode divergir de ``len(cjsg(...))`` no caminho
    # normal quando há documentos republicados (a mesma chave em janelas
    # distintas).
    #
    # Para na primeira falha, de propósito, ao contrário do caminho normal
    # (:func:`juscraper.courts._esaj.janelas.baixar_janelas`), que tenta todas
    # as janelas e levanta ``ColetaParcialError`` com o parcial: ``count_only``
    # propaga o erro com uma nota que diz qual janela foi, porque a contagem
    # parcial não tem uso.
    #
    # O tribunal que ainda não implementa ``count_only`` não herda este mixin: o
    # ``extra='forbid'`` da classe concreta recusa o filtro com
    # :class:`TypeError`, e quem usa entende que o endpoint ainda não o tem.
    # Hoje (refs #92): ``cjsg`` da família eSAJ (TJAC, TJAL, TJAM, TJCE, TJMS e
    # TJSP) e ``cjpg`` do TJSP.
    #
    # Como em :class:`AutoChunkMixin`, o método público consome ``count_only``
    # antes da validação completa do schema: o caminho de contagem chama a
    # sondagem direto, sem passar por ``cjsg_download``/``cjpg_download``. O
    # mixin documenta a API pública e serve de rede de segurança pela paridade
    # de assinatura e docstring.
    count_only: bool = Field(
        default=False, description="Devolve só o total de resultados (``int``), sem baixar as páginas."
    )


class OutputRelatoriaMixin(BaseModel):
    """Colunas de relatoria comuns a vários ``cjsg``."""

    relator: str | None = None
    orgao_julgador: str | None = None


class OutputDataPublicacaoMixin(BaseModel):
    """Coluna ``data_publicacao`` dos ``cjsg``."""

    data_publicacao: date | None = None
