"""Mixins compartilhados extraidos por evidencia (refs #93).

A promocao para este modulo obedece a regra de generalizacao sob demanda do
#84: so mixin quando a evidencia concreta mostra que >= 2 tribunais usam o
mesmo conjunto de campos com o mesmo significado.

Atual:

- :class:`PaginasMixin` — contrato unico de ``paginas``
  (``int | list[int] | range | None``) usado por :class:`SearchBase` (cjsg/cjpg
  de todos os tribunais) e por :class:`InputListarProcessosDataJud`. DataJud
  nao tem ``pesquisa``, entao herda direto o mixin em vez de :class:`SearchBase`.
- :class:`DataJulgamentoMixin` — filtro de Input (~13 tribunais).
- :class:`DataPublicacaoMixin` — filtro de Input (~11 tribunais).
- :class:`AutoChunkMixin` — flag de Input (familia eSAJ; cjsg + cjpg).
- :class:`CountOnlyMixin` — flag de Input que muda o tipo de retorno para
  ``int`` (familia eSAJ cjsg + TJSP cjpg). Refs #92.
- :class:`RetomadaMixin` — pasta ``retomada`` da coleta retomavel (metodos
  cujo download passa pelo laco de paginas comum ou pela divisao por data).
- :class:`DiretorioMixin` — pasta ``diretorio`` dos downloads em lote (eSAJ,
  STM, TSE).
- :class:`DownloadPecasMixin` — ``download_pecas`` e ``diretorio`` dos metodos
  compostos que baixam pecas (``cpopg``/``cposg`` do PJe, TRF5, TJPE e o
  ``cpopg`` do TJSP), com a regra entre os dois.
- :class:`OutputRelatoriaMixin` — colunas de Output (>= 10 parsers cjsg
  concretos).
- :class:`OutputDataPublicacaoMixin` — coluna de Output (>= 9 parsers).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationInfo, field_validator, model_validator

from ..core.avisos import avisar
from ..utils.pagination import selecao_de_paginas
from .types import DataConvertida, InteiroSemBool, PaginasNormalizadas


class PaginasMixin(BaseModel):
    """Contrato unico de ``paginas`` (refs #118).

    ``paginas`` e **1-based em todos os raspadores** — ``paginas=3`` equivale
    a ``range(1, 4)`` e baixa as paginas 1, 2 e 3. ``paginas=0`` e invalido.
    ``None`` (default) significa "todas as paginas disponiveis" — o scraper
    consulta o backend para descobrir o total. O schema aceita as 4 formas
    para refletir a API publica; o raspador le
    :attr:`paginas_normalizadas`, que ja vem sem o ``int``.

    Schemas concretos **nao devem redeclarar** ``paginas`` — qualquer
    divergencia por tribunal vira bug a ser corrigido, nao particularidade
    a ser documentada. ``arbitrary_types_allowed=True`` e necessario porque
    ``range`` nao e um tipo nativo do pydantic.
    """

    # ``range`` precisa preceder ``list``: o pydantic tenta as variantes da
    # union em ordem e percorreria todo o range ao testa-lo como ``list[int]``.
    # ``InteiroSemBool``: sem ele o pydantic coage ``True`` para a pagina 1.
    paginas: InteiroSemBool | range | list[InteiroSemBool] | None = None

    model_config = ConfigDict(arbitrary_types_allowed=True)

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
    """Filtro opcional por intervalo de data de julgamento.

    Tribunais que nao suportam este filtro **nao devem herdar** deste mixin
    — ``extra="forbid"`` da classe concreta vai rejeitar
    ``data_julgamento_*`` corretamente, sinalizando ao usuario que a busca
    nao aceita o filtro.

    O campo guarda a data ja convertida para ``BACKEND_DATE_FORMAT``
    (:data:`DataConvertida`), e o metodo publico aceita tambem
    ``datetime.date``/``datetime.datetime``: o pipeline de input do raspador converte antes do pydantic, com
    :func:`~juscraper.utils.params.coerce_brazilian_date` (via
    :func:`~juscraper.utils.params.apply_input_pipeline_search` na maioria
    dos tribunais).
    """

    data_julgamento_inicio: DataConvertida = None
    data_julgamento_fim: DataConvertida = None


class DataPublicacaoMixin(BaseModel):
    """Filtro opcional por intervalo de data de publicacao.

    Tribunais que nao suportam este filtro **nao devem herdar** deste mixin
    — ``extra="forbid"`` da classe concreta vai rejeitar ``data_publicacao_*``
    corretamente, sinalizando ao usuario que a busca nao aceita o filtro.

    Anotacao :data:`DataConvertida`, como em :class:`DataJulgamentoMixin`.
    """

    data_publicacao_inicio: DataConvertida = None
    data_publicacao_fim: DataConvertida = None


class UmaDataSoMixin(DataJulgamentoMixin, DataPublicacaoMixin):
    """Os dois filtros de data, para o portal que tem um intervalo só e um seletor de qual data ele filtra.

    O formulário do TJRR ("Procedimento") e o do TRF3 (``data_tipo``) mandam um
    par de datas e dizem se ele vale para o julgamento ou para a publicação;
    ``data_julgamento_*`` e ``data_publicacao_*`` juntos levantam
    ``ValidationError``, com a mensagem :data:`MENSAGEM_UMA_DATA_SO`, antes de
    qualquer pedido. O download manda o par informado (:meth:`por_publicacao`).
    ``tests/test_filtros_pelo_nome_gates.py`` reprova cópia desta regra fora daqui,
    e o teste de release (``tests/_helpers.py``) lê a herança para não pedir as
    duas datas juntas.
    """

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
    """Flag opcional ``auto_chunk`` para endpoints com teto de janela (issue #130).

    Default ``True``: quando o intervalo ``data_julgamento_*`` excede o teto
    do tribunal (eSAJ: 1 ano), o scraper divide internamente em janelas,
    baixa cada uma, concatena e deduplica. ``auto_chunk=False`` mantem o
    comportamento estrito (``ValueError`` em janelas longas) — util para
    validar input antes de submeter um job pesado.

    Tribunais que aceitam intervalos arbitrarios **nao devem herdar** deste
    mixin — ``extra='forbid'`` da classe concreta rejeita o flag e o usuario
    entende que a busca nao tem teto a contornar. Usam a familia eSAJ
    (cjsg em TJSP/TJAC/TJAL/TJAM/TJCE/TJMS, cjpg em TJSP e TJMS) e, com outro
    teto, o cjsg do TJBA, TJMT, TJPA, TJPB e TJRO, o listar_comunicacoes do
    ComunicaCNJ e o listar_decisoes do Falcao: la o
    portal corta a busca (ou a contagem) em 10.000
    resultados, e ``auto_chunk=True`` com ``paginas=None`` divide por data a
    busca que passa disso (``juscraper.utils.divisao_por_data``);
    ``auto_chunk=False`` baixa ate o teto e avisa. O cjsg do TJPE tambem,
    com a contagem parada em 10.000. O cjsg do TJMG tambem: o
    portal recusa a busca com mais de cerca de 5.000 resultados ("muitos
    resultados"), que e dividida por data de julgamento; com
    ``auto_chunk=False``, ela levanta ``ValueError``.

    Nota: na familia eSAJ o flag ``auto_chunk`` e popado por
    ``dividir_em_janelas`` (``courts/_esaj/janelas.py``) **antes** da validacao
    do schema, e a entrada fica com o default (a identidade da pasta de
    ``retomada`` nao muda com ele); so o TJSP com ``fonte="eproc"`` ou
    ``"ambos"`` o le do schema. Na busca do eSAJ, o mixin nao bloqueia
    nada — ele serve como **documentacao executavel** (cobertura via
    ``tests/schemas/test_cjsg_schemas.py::TestAutoChunkMixin``) e como rede de
    seguranca caso algum chamador interno bypassem o pop. No TJBA, TJMG,
    TJMT, TJPA, TJPB, TJRO, ComunicaCNJ e Falcao o flag passa pelo schema e e
    lido dele.
    """

    auto_chunk: bool = Field(
        default=True,
        description="Divide por data a busca que passa do teto do portal e junta as partes, sem repetir linha; "
        "``False`` mantém a busca inteira, e o teto vale.",
    )


class RetomadaMixin(BaseModel):
    """Pasta opcional ``retomada`` da coleta retomável.

    Com ela, cada página lida vai para a pasta, e repetir a chamada com os
    mesmos parâmetros e a mesma pasta baixa só o que falta
    (:mod:`juscraper.utils.pagination.retomada`). A herdam os métodos cujo
    download passa pelo laço de páginas comum ou pela divisão por data, o
    ``cjsg`` e o ``cjpg`` do eSAJ, que gravam pelo mesmo motor, as buscas
    por cursor (o ``listar_processos`` do DataJud e a ``pesquisa`` do
    PDPJ), o ``listar_decisoes`` do Falcão e o do STF — todos gravando no
    mesmo banco SQLite (``retomada.sqlite``).
    """

    retomada: str | Path | None = Field(
        default=None,
        description="Pasta da coleta retomável: repetida com os mesmos parâmetros e a mesma pasta, "
        "a chamada baixa só o que falta.",
    )
    _fins_abertos: dict[str, str] = PrivateAttr(default_factory=dict)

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
    """Pasta ``diretorio`` onde o método grava o que baixa (PDFs, peças).

    Aceita texto ou :class:`~pathlib.Path`, como ``retomada``. Os schemas com
    o campo o herdam daqui, e ``tests/schemas/test_diretorio_aceita_path.py``
    confere que nenhum schema nem método público volta a declarar
    ``diretorio`` sem ``Path``.
    """

    diretorio: str | Path | None = None


class DownloadPecasMixin(DiretorioMixin):
    """``download_pecas`` e ``diretorio`` dos métodos compostos que baixam as peças do processo.

    ``diretorio`` sem ``download_pecas=True`` não baixa nada, e o pedido
    sumiria em silêncio: o validador emite um ``UserWarning``. É aviso, e não
    erro, porque a consulta segue e o resultado (os dados do processo)
    continua usável. A mensagem começa pelo método público quando quem valida
    o informa em ``context={"metodo": ...}``
    (``schema.model_validate(..., context=...)``).

    O schema com regra mais estrita sobrescreve
    :meth:`_diretorio_com_download_pecas` com o mesmo nome (o ``cpopg`` do
    TJSP, que apaga a pasta em que baixou, recusa as duas metades soltas).
    """

    download_pecas: bool = False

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
    """Flag opcional ``count_only`` para probe pre-scraping (issue #92).

    Default ``False``. Quando ``True``, o metodo publico (``cjsg``/``cjpg``):

    - Faz **uma unica** chamada de rede por janela (POST inicial + 1 GET no
      caso eSAJ; 1 GET no caso CJPG).
    - Extrai ``n_results`` do HTML via ``cjsg_n_results``/``cjpg_n_results``.
    - Retorna ``int`` em vez de ``pd.DataFrame``.
    - **Nao** salva HTML em disco, **nao** parseia conteudo.

    Multi-janela: se ``auto_chunk=True`` e o intervalo ``data_julgamento_*``
    excede o teto do tribunal (eSAJ: 1 ano), o metodo itera as janelas
    disjuntas (:func:`juscraper.utils.params.iter_date_windows`) e **soma
    as contagens**. Soma bruta — sem dedup por ``cd_acordao``/``cd_documento``.
    Util para estimativa de wall-clock; pode divergir de ``len(cjsg(...))``
    no caminho normal quando ha documentos republicados (mesma chave em
    janelas distintas).

    **Fail-fast no auto-chunk** (divergencia deliberada do caminho normal):
    o caminho normal (:func:`juscraper.courts._esaj.janelas.baixar_janelas`)
    tenta todas as janelas e levanta ``ColetaParcialError`` com o parcial.
    ``count_only`` para na primeira janela que falha e propaga o erro com
    uma nota que diz qual janela foi. Contagem parcial nao tem uso, entao
    nao vale carrega-la.

    Tribunais que ainda nao implementam ``count_only`` **nao devem herdar**
    deste mixin — ``extra='forbid'`` da classe concreta rejeita o flag com
    :class:`TypeError`, sinalizando ao usuario que o endpoint nao expoe a
    feature ainda. Hoje (refs #92): familia eSAJ cjsg (TJAC/TJAL/TJAM/TJCE/
    TJMS/TJSP) + TJSP cjpg.

    Nota: como :class:`AutoChunkMixin`, o flag ``count_only`` e consumido
    no metodo publico **antes** da validacao completa do schema — o caminho
    count_only chama o probe diretamente e nao passa por ``cjsg_download``/
    ``cjpg_download``. O mixin documenta a API publica e da rede de seguranca
    via paridade de assinatura/docstring.
    """

    count_only: bool = Field(
        default=False, description="Devolve só o total de resultados (``int``), sem baixar as páginas."
    )


class OutputRelatoriaMixin(BaseModel):
    """Colunas de relatoria observaveis em parsers cjsg concretos.

    Presente em >= 10 parsers (eSAJ, TJBA, TJRN, TJRS, TJMG, TJPR, TJPA,
    TJRJ, TJMT, TJTO). ``extra='allow'`` da classe concreta cobre colunas
    auxiliares (``relator_id``, ``orgao_julgador_id``, etc.).
    """

    relator: str | None = None
    orgao_julgador: str | None = None


class OutputDataPublicacaoMixin(BaseModel):
    """Coluna de saida ``data_publicacao`` (parsers cjsg).

    Aceita ``date`` (parsers que convertem via ``pd.to_datetime(...).dt.date``)
    ou ``str`` (parsers que entregam ainda nao parseado). Convergir para
    ``date`` e meta de cada refactor individual do #84; ate la, ``date | str``
    reflete o estado real sem forcar conversao.
    """

    data_publicacao: date | str | None = None
