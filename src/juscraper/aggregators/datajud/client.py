"""Raspador da API pública do DataJud (CNJ)."""
from __future__ import annotations

import functools
import logging
from collections.abc import Callable, Iterator, Mapping
from importlib import import_module
from typing import TYPE_CHECKING, Any, ClassVar

from juscraper.common.sob_demanda import (
    atributo_sob_demanda,
    modulo_sob_demanda,
    np,
    pd,
    requests,
)
from juscraper.common.sob_demanda import tqdm_auto as tqdm

from ...core.exceptions import ColetaParcialError
from ...core.http import HTTPScraper, RequestPolicy
from ...core.intervalo import IntervaloEntrePedidos
from ...core.prazos import timeout_valido

if TYPE_CHECKING:
    from ...core import failures as _failures
    from ...core import tabelas as _tabelas
    from ...utils import consulta_em_lote as _consulta_em_lote
    from ...utils import lote as _lote
    from ...utils import pagination as _pagination
    from ...utils import params as _params
    from ...utils.pagination import ColetaPorCursor, Paginas
    from ...utils.pagination import retomada as _retomada
    from ...utils.pagination.retomada import Retomada
    from . import chave as _chave
    from . import contagem as _contagem
    from . import download as _download
    from . import mappings as _mappings
    from . import paginacao as _paginacao
    from . import parse as _parse
    from . import schemas as _schemas
    from . import tabelas as _tabelas_dos_movimentos
    from .mappings import AliasSelection
    from .parse import TotalDaConsulta, parse_datajud_api_response
    from .schemas import InputContarProcessosDataJud, InputListarProcessosDataJud
else:
    _failures = modulo_sob_demanda("juscraper.core.failures")
    _tabelas = modulo_sob_demanda("juscraper.core.tabelas")
    _consulta_em_lote = modulo_sob_demanda("juscraper.utils.consulta_em_lote")
    _lote = modulo_sob_demanda("juscraper.utils.lote")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _retomada = modulo_sob_demanda("juscraper.utils.pagination.retomada")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _chave = modulo_sob_demanda("juscraper.aggregators.datajud.chave")
    _contagem = modulo_sob_demanda("juscraper.aggregators.datajud.contagem")
    _download = modulo_sob_demanda("juscraper.aggregators.datajud.download")
    _mappings = modulo_sob_demanda("juscraper.aggregators.datajud.mappings")
    _paginacao = modulo_sob_demanda("juscraper.aggregators.datajud.paginacao")
    _parse = modulo_sob_demanda("juscraper.aggregators.datajud.parse")
    _schemas = modulo_sob_demanda("juscraper.aggregators.datajud.schemas")
    _tabelas_dos_movimentos = modulo_sob_demanda("juscraper.aggregators.datajud.tabelas")

    def __getattr__(nome: str) -> object:
        """Mantém ``call_datajud_api`` e ``parse_datajud_api_response`` acessíveis para patches em testes."""
        if nome == "call_datajud_api":
            valor = _download.call_datajud_api
            globals()[nome] = valor
            return valor
        if nome == "parse_datajud_api_response":
            valor = _parse.parse_datajud_api_response
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")

logger = logging.getLogger(__name__)
_STATUS_REPETIVEIS: frozenset[int] = frozenset({429, 502, 503})


def _parse_pagina(
    api_response: dict[str, Any],
    *,
    mostrar_movs: bool,
    diagnostico: str,
) -> pd.DataFrame:
    """Converte uma página; a falha sobe como coleta parcial, com a resposta parcial da página, se houver."""
    parse_fn: Callable[..., pd.DataFrame] = (
        parse_datajud_api_response
        if TYPE_CHECKING
        else (globals().get("parse_datajud_api_response") or _parse.parse_datajud_api_response)
    )
    try:
        return parse_fn(api_response, mostrar_movs=mostrar_movs)
    except Exception as exc:
        if not _failures.repetir_resolve(exc):
            raise
        partes = (diagnostico, _paginacao.descrever_resposta_parcial(api_response), "Erro ao parsear a resposta.")
        raise ColetaParcialError(
            " ".join(filter(None, partes)),
            resultado=pd.DataFrame(),
            falhas=[(None, None, exc)],
        ) from exc


class DatajudScraper(HTTPScraper):
    """Raspador da API pública do DataJud (CNJ).

    As buscas repetem 429, 502 e 503 com espera; em 504 ou timeout, a busca é
    refeita uma vez com ``size`` menor.
    """

    # Chave pública oficial da API Pública do Datajud (CNJ): documentada e
    # idêntica para todos os usuários — não é um segredo vazado. O CNJ a troca
    # de tempos em tempos (``chave.WIKI_DA_CHAVE``): esta é a da wiki em 18/12/2026,
    # e a anterior volta HTTP 401 desde 09/12/2026.
    DEFAULT_API_KEY = "TXpyMllLSUJIOW84aDU4bldtY2M6ZnQxaTN0WkxRcENaanQzWU9aRGw2dw=="
    BASE_API_URL = "https://api-publica.datajud.cnj.jus.br"

    # Schema pydantic da API publica (``extra="forbid"``) de ``listar_processos``.
    if TYPE_CHECKING:
        INPUT_LISTAR_PROCESSOS: ClassVar[type[InputListarProcessosDataJud]]
    else:
        INPUT_LISTAR_PROCESSOS = atributo_sob_demanda(
            "juscraper.aggregators.datajud.schemas:InputListarProcessosDataJud"
        )

    # Um perfil só, para ``listar_processos`` e ``contar_processos``. Os status
    # repetíveis e o retry em timeout ficam fixos: com o 504 entre os status, o
    # fallback de ``size`` descrito no Note da classe não agiria, e o retry em
    # timeout o adiaria. ``__init__`` recusa ajuste deles em vez de ignorá-lo.
    # O 401 é o da credencial de quem usa: sai CredencialRecusadaError, que propaga em todo laço.
    credencial_de_quem_usa: ClassVar[bool] = True
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "busca": RequestPolicy(timeout=60, retryable_statuses=_STATUS_REPETIVEIS),
    }
    # O ``timeout`` é validado em ``_validar_politica``, sem ``None``; os demais, pela ``RequestPolicy``.
    CAMPOS_POLITICA_SUPORTADOS: ClassVar[frozenset[str]] = frozenset(
        {"timeout", "max_retries", "base_backoff", "max_backoff", "max_retry_after"}
    )

    def __init__(
        self,
        api_key: str | None = None,
        *,
        sleep_time: float = 0.5,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador do DataJud.

        Args:
            api_key: Chave da API pública. Default: :attr:`DEFAULT_API_KEY`,
                a chave pública do CNJ. O CNJ troca essa chave de tempos em
                tempos e publica a vigente em :data:`~juscraper.aggregators.datajud.chave.WIKI_DA_CHAVE`; com a
                chave padrão recusada (HTTP 401), passe a vigente aqui.
            sleep_time: Intervalo mínimo, em segundos, do fim de uma busca ao
                começo da seguinte: entre as páginas e, em
                :meth:`contar_processos`, entre os tribunais.
            politica: Ajuste do perfil HTTP ``"busca"``, usado por
                :meth:`listar_processos` e :meth:`contar_processos`, como em
                ``politica={"busca": {"timeout": 180, "max_retries": 5}}``.
                Aceita cinco campos. ``timeout`` (default 60 s) é um número
                positivo e finito de segundos ou o par ``(conexão, leitura)``;
                ``None``, que esperaria indefinidamente, é recusado. Consultas
                grandes podem passar de 60 s já na primeira página.
                ``max_retries`` (default 3, contando a primeira),
                ``base_backoff`` (default 2, espera de ``base_backoff **
                tentativa`` segundos, ou o ``Retry-After`` numérico),
                ``max_backoff`` (default 300, teto em segundos dessa espera
                exponencial) e ``max_retry_after`` (default 300, teto em
                segundos do ``Retry-After``) regem as novas tentativas em HTTP
                429, 502 e 503, como o 429 que o DataJud devolve quando a fila
                de busca enche.

        Raises:
            ValueError: Quando ``politica`` cita perfil desconhecido, campo
                fora dos cinco aceitos ou valor inválido.
        """
        # Valida antes do core: campo sem efeito no DataJud não chega a ser
        # validado (com outra mensagem, ou outro tipo de erro) pela
        # ``RequestPolicy``.
        self._validar_politica(politica)
        super().__init__(
            "DatajudAPI",
            sleep_time=sleep_time,
            politica=politica,
        )
        self.api_key = api_key or self.DEFAULT_API_KEY
        # Loga só se a chave veio do usuário ou é a padrão, nunca a chave.
        logger.info(  # nosemgrep: python-logger-credential-disclosure
            "DatajudScraper initialized. API Key: %s.",
            "Provided" if api_key else "Default",
        )

    @property
    def _usa_chave_padrao(self) -> bool:
        """Diz se a busca vai com :attr:`DEFAULT_API_KEY`, para a mensagem do 401."""
        return self.api_key == self.DEFAULT_API_KEY

    @classmethod
    def _validar_politica(cls, politica: Mapping[str, Any] | None) -> None:
        """Recusa em ``politica=`` o que o transporte do DataJud não usa ou não aceita.

        Roda antes do ``HTTPScraper.__init__`` para que ``retryable_statuses`` e afins
        recebam a explicação do DataJud. Perfil desconhecido e ajuste que não
        é dict são pulados e ficam com a mensagem do core, que os valida em
        seguida. O perfil desconhecido é pulado mesmo com campo recusado: a
        mensagem de campo citaria um perfil que o raspador não declara.
        """
        for nome, ajuste in (politica or {}).items():
            if nome not in cls.perfis_http or not isinstance(ajuste, Mapping):
                continue
            nao_suportados = set(ajuste) - cls.CAMPOS_POLITICA_SUPORTADOS
            if nao_suportados:
                raise ValueError(
                    f"DatajudScraper só aceita {sorted(cls.CAMPOS_POLITICA_SUPORTADOS)} "
                    f"em politica={{{nome!r}: ...}}; recebido {sorted(nao_suportados)}. "
                    "Os demais ficam fixos: com o 504 entre os status repetíveis, o fallback "
                    "de size não agiria, e o retry em timeout o adiaria."
                )
            if "timeout" in ajuste and not timeout_valido(ajuste["timeout"], aceita_none=False):
                raise ValueError(
                    f"timeout inválido em politica={{{nome!r}: ...}}: {ajuste['timeout']!r}. "
                    "Use um número positivo e finito de segundos ou o par (conexão, leitura)."
                )

    def contar_processos(self, **kwargs: Any) -> pd.DataFrame:
        """Conta processos no DataJud, por tribunal, sem baixar nenhum.

        Útil para medir uma coleta antes de fazê-la. Pede a contagem exata
        (``size=0`` e ``track_total_hits``). O que se conta são registros, um
        por grau em que o processo tramitou: o que teve recurso conta mais de
        uma vez. A contagem é do que está no índice, e não do que o tribunal
        recebeu: em alguns tribunais faltam muitos processos antigos, e uma série
        por ano pode crescer só por isso (ver
        [O que os sistemas dos tribunais fazem sem avisar](../condutas-dos-sistemas.md)).

        O tempo de uma contagem grande varia com a carga do servidor, e não só com o
        período pedido. Se ``error`` for ``"timeout"`` ou ``"http_504"``, repita a chamada.

        Args:
            **kwargs: [Filtros](../filtros.md#InputContarProcessosDataJud) de
                :class:`InputContarProcessosDataJud`: os de :meth:`listar_processos`,
                sem a paginação. ``None`` omite o filtro.

        Returns:
            Uma linha por tribunal, com ``tribunal``, ``alias`` (índice),
                ``count`` (``Int64``) e ``relation`` (``"eq"`` exato ou ``"gte"``
                truncado). Na consulta que falha, ``count`` sai ``<NA>`` e ``error``
                traz o motivo (``"http_500"``, ``"timeout"``, ``"json_invalido"``,
                ``"retry_esgotado_429"``, ``"conexao"``, ``"resposta_inesperada"``,
                ``"resposta_parcial"``...); o motivo que encerra, como o bloqueio,
                deixa os tribunais seguintes sem pedido. Interrupção manual e
                ``ImportError`` propagam como vieram.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, combinação recusada
                (``ano_ajuizamento`` com ``data_ajuizamento_*``, ``query`` com outro
                filtro) ou busca sem ``tribunal`` e sem ``numero_processo``.
            requests.HTTPError: No 401 (chave recusada), que interrompe a
                contagem; as notas trazem as falhas anteriores e onde está a chave
                vigente, a passar em ``api_key=``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> dj = jus.scraper("datajud")
            >>> dj.contar_processos(tribunal="TJSP", ano_ajuizamento=2023, classe="436")
              tribunal             alias  count relation error
            0     TJSP  api_publica_tjsp  12345       eq   None
        """
        inp = _params.validar_entrada(
            _schemas.InputContarProcessosDataJud, "DatajudScraper.contar_processos()", kwargs
        )

        # Como em ``listar_processos``, o ``numero_processo`` que cruza tribunais vai a cada um só com os seus.
        target_aliases = _mappings.aliases_da_busca(inp.tribunal, inp.numero_processo)
        falhas: list[tuple[str, BaseException]] = []
        colunas = ["tribunal", "alias", "count", "relation", "error"]  # Int64: com None de falha, viraria float
        try:
            # O laço de itens comum: intervalo entre tribunais, também depois de um
            # que falhou, e o motivo que encerra deixa os seguintes sem pedido.
            return _lote.coletar_linhas_por_item(
                target_aliases,
                _lote.ColetaPorItem(
                    _consulta_em_lote.LoteDeItens(
                        lambda selecao: self._contar_alias(inp, selecao, falhas),
                        lambda selecao, motivo: _lote.LinhasDoItem(
                            [
                                _contagem.linha_de_falha(
                                    _mappings.ALIAS_TO_TRIBUNAL.get(selecao[0], ""), selecao[0], motivo, "sem pedido"
                                )
                            ],
                            motivo,
                        ),
                        sleep_time=self.sleep_time,
                    ),
                    lambda linhas: pd.DataFrame(linhas, columns=colunas).astype({"count": "Int64"}),
                ),
            )
        except requests.HTTPError as exc:
            credencial_recusada = import_module("juscraper.core.exceptions").CredencialRecusadaError
            if isinstance(exc, credencial_recusada):
                _chave.anotar_chave_recusada(
                    exc, falhas, "contagem(ns) de tribunal", chave_padrao=self._usa_chave_padrao
                )
            raise

    def _contar_alias(
        self, inp: InputContarProcessosDataJud, selecao: AliasSelection, falhas: list[tuple[str, BaseException]]
    ) -> _lote.LinhasDoItem:
        """A contagem de um alias; a falha vira a linha dele, com o motivo, e entra em ``falhas``.

        O destino de cada falha é o de :func:`~juscraper.core.failures.destino_da_falha`.
        """
        alias, cnjs = selecao
        tribunal_sigla = _mappings.ALIAS_TO_TRIBUNAL.get(alias, "")
        with _failures.capturar_falha_do_item() as falha:
            api_response = self._buscar(alias, _download.build_contar_processos_payload(inp, numero_processo=cnjs))
            return _lote.LinhasDoItem([_contagem.linha_da_contagem(tribunal_sigla, alias, api_response)], None)
        falhas.append((alias, falha.exc))
        return _lote.LinhasDoItem(
            [_contagem.linha_de_falha(tribunal_sigla, alias, falha.motivo, falha.exc)], falha.motivo
        )

    def _buscar(self, alias: str, query_payload: dict[str, Any]) -> dict[str, Any]:
        """Busca no alias pelo perfil ``"busca"``; falhas sobem como em :func:`call_datajud_api`."""
        chamar: Callable[..., dict[str, Any]] = globals().get("call_datajud_api") or _download.call_datajud_api
        return chamar(scraper=self, alias=alias, query_payload=query_payload)

    def listar_processos(
        self,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Lista processos do DataJud via API pública do CNJ.

        Os processos vêm na ordem do identificador interno do DataJud, que começa
        pelo tribunal, pela classe e pelo grau. As primeiras páginas trazem, em
        geral, processos de uma classe só, e ``paginas=1`` não serve de amostra. Sem
        ``paginas``, a coleta baixa todos os processos da busca, e o tribunal inteiro
        se não houver filtro; acima de 100 pedidos por tribunal, sai um
        ``UserWarning`` com o total e o número de pedidos. :meth:`contar_processos`
        dá o total antes.

        O índice sai de ``tribunal`` ou dos dígitos de ``numero_processo``, que
        pode cruzar tribunais. As datas vão a ``dataAjuizamento`` nas duas formas
        que os tribunais gravam (ISO e ``AAAAMMDDhhmmss``). O número da Justiça
        Federal de Minas anterior ao TRF6 (``4.01.38xx``) é procurado no TRF1 e no
        TRF6, e o processo que está nos dois sai com os registros de cada um. O DataJud
        não tem todos os processos: sem ``paginas``, um
        :class:`~juscraper.aggregators.datajud.exceptions.NumerosNaoEncontradosWarning`
        diz quantos números não vieram, e quais.

        Com ``retomada``, cada busca vai para a pasta com o cursor da seguinte;
        repetir a chamada com os mesmos parâmetros e a mesma pasta continua de
        onde parou, e o retorno traz a pasta inteira.

        Args:
            paginas: Páginas 1-based: ``int`` (``3`` são as três primeiras),
                ``list``, ``range`` ou ``None`` (todas). O cursor ``search_after``
                só avança: a coleta percorre da página 1 até a maior pedida e
                descarta as demais.
            **kwargs: [Filtros](../filtros.md#InputListarProcessosDataJud) de
                :class:`InputListarProcessosDataJud`. ``None`` omite o filtro.

        Returns:
            Uma linha por processo, com o ``_source`` do Elasticsearch em camelCase,
                menos o número do processo, que sai em ``processo``, no formato CNJ,
                e os dicionários ``classe`` e ``orgaoJulgador``, abertos em ``classe``
                e ``orgao_julgador`` (o nome) e ``classe_codigo``,
                ``orgao_julgador_codigo`` e ``orgao_julgador_codigo_municipio_ibge``.
                ``assuntos`` segue a lista da API.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, combinação recusada
                (``ano_ajuizamento`` com ``data_ajuizamento_*``, ``query`` com outro
                filtro) ou busca sem ``tribunal`` e sem ``numero_processo``.
            ColetaParcialError: Falha depois de começar a coleta: HTTP, timeout,
                JSON inválido, resposta parcial do Elasticsearch ou cursor que não
                avançou. ``resultado`` traz o que veio (inclusive os ``hits`` válidos
                de uma resposta parcial), ``falhas`` as falhas e
                ``causa_original(erro)`` chega à causa, como ``RetryExhaustedError``
                (``.status_code``) ou ``InvalidJSONResponseError`` (``.url``,
                ``.status_code``, ``.snippet``).
            requests.HTTPError: No 401 (chave recusada), que interrompe a coleta
                sem consultar os aliases seguintes; as notas trazem as falhas
                anteriores e onde está a chave vigente, a passar em ``api_key=``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> dj = jus.scraper("datajud")
            >>> df = dj.listar_processos(
            ...     tribunal="TRF1",
            ...     data_ajuizamento_inicio="2024-01-01",
            ...     data_ajuizamento_fim="2024-03-31",
            ...     tipos_movimentacao=["decisao", "sentenca"],
            ...     paginas=range(1, 3),
            ... )
            >>> # query Elasticsearch, para o que os filtros não expressam
            >>> df = dj.listar_processos(
            ...     tribunal="TRF1",
            ...     query={"bool": {"must_not": [{"exists": {"field": "orgaoJulgador.nome"}}]}},
            ...     paginas=1,
            ... )
        """
        inp = _params.validar_entrada(
            _schemas.InputListarProcessosDataJud,
            "DatajudScraper.listar_processos()",
            {"paginas": _params.normalize_paginas(paginas), **kwargs},
        )
        aliases = _mappings.aliases_da_busca(inp.tribunal, inp.numero_processo)
        coletado = _pagination.baixar_com_retomada(
            inp,
            tribunal="DataJud",
            metodo="listar_processos",
            opcoes=_retomada.OpcoesDaPasta(unidade="cursor", identidade=_download.codigos_na_identidade(inp)),
            baixar=lambda retomada: self._listar_aliases(aliases, inp, inp.paginas_normalizadas, retomada),
        )
        if isinstance(coletado, str):
            coletado = _pagination.tabela_da_retomada(
                coletado, lambda _: _parse.tabela_vazia(), tribunal="DataJud", metodo="listar_processos",
            )
        _paginacao.avisar_numeros_nao_encontrados(inp, coletado)
        return coletado

    @staticmethod
    def tabela_movimentos(processos: pd.DataFrame) -> pd.DataFrame:
        """Abre os movimentos de ``listar_processos(mostrar_movs=True)``: uma linha por movimento, sem pedido novo.

        A API não diz quem pratica cada ato. ``agente`` e ``ramo`` saem da tabela de
        movimentos do CNJ (TPU, versão de 05/11/2026), em que todo código fica abaixo
        de ``Magistrado`` ou de ``Serventuário``:

        - o agente é o da tabela, e não a pessoa que praticou o ato. A juntada de
          petição sai como ``Serventuário``, embora a petição seja do advogado, e o ato
          do assessor não se separa do ato do juiz;
        - o movimento sem código, ou com código fora da tabela, sai com ``agente`` e
          ``ramo`` vazios;
        - o DataJud pode ter menos movimentos que o portal do tribunal, e parte dos
          processos vem sem nenhum: eles não têm linha aqui.

        Args:
            processos: A tabela de :meth:`listar_processos` com ``mostrar_movs=True``,
                inteira ou filtrada.

        Returns:
            Uma linha por movimento, na ordem dos processos e, em cada um, da data:
                ``processo``, ``tribunal``, ``grau`` e ``id`` (o registro do DataJud), ``data``
                e ``data_hora`` (como a API grava: ela diz UTC, mas no TJES é a hora de Brasília), ``codigo`` e
                ``movimento`` (o nome que a API traz ou, na falta dele, o da tabela do CNJ),
                ``complementos``, em texto, ``orgao_julgador`` (o do movimento), ``agente`` e
                ``ramo`` (o nível abaixo do agente, como ``Despacho`` ou ``Distribuidor``).

        Raises:
            ValueError: Tabela sem a coluna ``movimentos``.
            TypeError: Coluna ``movimentos`` em texto, como volta de um CSV.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> dj = jus.scraper("datajud")
            >>> processos = dj.listar_processos(numero_processo="1000413-22.2017.8.26.0415", mostrar_movs=True)
            >>> movimentos = dj.tabela_movimentos(processos)
            >>> movimentos.groupby("agente").size()
        """
        return _tabelas_dos_movimentos.tabela_movimentos(processos)

    @staticmethod
    def tabela_resultados(processos: pd.DataFrame) -> pd.DataFrame:
        """Diz o resultado do julgamento de cada processo (procedente, acordo, não provido...), sem pedido novo.

        O resultado sai dos movimentos de ``listar_processos(mostrar_movs=True)``, pela
        tabela de movimentos do CNJ (TPU, versão de 05/11/2026). É o que o tribunal
        registrou, e não a leitura da decisão:

        - num processo com mais de um julgamento, ``resultado`` é o do primeiro. Os
          outros ficam em ``demais_resultados``, com a data. A sentença pode ter sido
          anulada depois, e a de uma ação pode vir antes da de outra no mesmo processo;
        - os julgamentos do mesmo instante, como os dos recursos das duas partes, saem na
          ordem do código: confira ``demais_resultados`` antes de contar;
        - os embargos de declaração, a pronúncia, a homologação da decisão de juiz leigo e o
          habeas corpus de ofício não dizem o resultado do processo e só aparecem em
          ``demais_resultados``;
        - o processo sem movimento de julgamento sai com ``resultado`` vazio, o que não
          quer dizer improcedente nem pendente: o DataJud pode não ter o movimento;
        - o julgamento sem categoria, como a decretação de falência, sai com ``resultado`` vazio e com
          ``codigo`` e ``movimento`` preenchidos.

        ``data`` e ``data_hora`` são como em :meth:`tabela_movimentos`, sem converter o fuso.
        As taxas de acerto medidas estão em
        `Resultado do julgamento no DataJud
        <https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html#resultado-do-julgamento-no-datajud>`__.

        Args:
            processos: A tabela de :meth:`listar_processos` com ``mostrar_movs=True``,
                inteira ou filtrada.

        Returns:
            Uma linha por registro do DataJud, na ordem da tabela recebida. O processo que
                passou por dois graus tem ao menos duas. As colunas são ``processo``, ``tribunal``,
                ``grau``, ``id``, ``resultado``, ``codigo`` e ``movimento`` (os do julgamento
                escolhido), ``data``, ``data_hora``, ``orgao_julgador`` e ``demais_resultados``, em
                texto. Os valores de ``resultado`` são:

                - do pedido: ``procedente``, ``procedente_em_parte``, ``improcedente``, ``acordo``,
                  ``renuncia``, ``prescricao_ou_decadencia``, ``sem_resolucao_do_merito`` e
                  ``extincao_da_execucao``;
                - de mandado de segurança, habeas corpus e semelhantes: ``concedido``,
                  ``concedido_em_parte`` e ``denegado``;
                - do processo penal: ``absolvicao_sumaria`` e ``extincao_da_punibilidade``. A
                  condenação sai como ``procedente``;
                - do recurso: ``provido``, ``provido_em_parte``, ``nao_provido``,
                  ``nao_conhecido``, ``seguimento_negado`` e ``prejudicado``.

        Raises:
            ValueError: Tabela sem a coluna ``movimentos``.
            TypeError: Coluna ``movimentos`` em texto, como volta de um CSV.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> dj = jus.scraper("datajud")
            >>> processos = dj.listar_processos(
            ...     tribunal="TJES", tipos_movimentacao=["sentenca"], mostrar_movs=True, paginas=1
            ... )
            >>> resultados = dj.tabela_resultados(processos)
            >>> resultados.groupby(["grau", "resultado"]).size()
        """
        return _tabelas_dos_movimentos.tabela_resultados(processos)

    def _listar_aliases(
        self,
        aliases: list[AliasSelection],
        inp: InputListarProcessosDataJud,
        paginas: Paginas | None,
        retomada: Retomada | None = None,
    ) -> pd.DataFrame:
        """Coleta cada alias; as falhas saem juntas num ``ColetaParcialError``, e o 401 interrompe a coleta.

        Com ``retomada``, cada alias grava na sua parte da pasta, e o
        ``ColetaParcialError`` traz a pasta inteira em ``resultado``. O 401
        (chave recusada) propaga como veio, pela matriz de falhas
        (``destino_da_falha``), com notas: as falhas dos aliases anteriores,
        os aliases não consultados e o que fazer com a chave.
        """
        frames = []
        parciais: list[tuple[str, ColetaParcialError]] = []  # ``(alias, parcial)``: a coleta parcial e a nota do 401
        for posicao, (alias, cnjs) in enumerate(aliases):
            try:
                frame = self._listar_processos_por_alias(
                    alias=alias,
                    numero_processo=cnjs,
                    inp=inp,
                    paginas=paginas,
                    retomada=None if retomada is None else retomada.parte(alias),
                )
            except ColetaParcialError as exc:
                frame = exc.resultado
                parciais.append((alias, exc))
            except requests.HTTPError as exc:
                credencial_recusada = import_module("juscraper.core.exceptions").CredencialRecusadaError
                if isinstance(exc, credencial_recusada):  # A chave inválida recusa todos os aliases.
                    _chave.anotar_chave_recusada(
                        exc,
                        parciais,
                        "coleta(s) de alias",
                        chave_padrao=self._usa_chave_padrao,
                        nao_consultados=_chave.aliases_nao_consultados(aliases[posicao + 1:]),
                    )
                raise
            frames.append(frame)

        resultado = _tabelas.juntar_tabelas(frames, _parse.tabela_vazia())
        falhas = [falha for _, parcial in parciais for falha in parcial.falhas]
        if falhas:  # o ``__cause__`` do erro da coleta é o primeiro parcial
            diagnosticos = [_failures.texto_do_erro(parcial) for _, parcial in parciais]
            _paginacao.levantar_coleta_parcial(diagnosticos, falhas, parciais[0][1], resultado, retomada)
        return resultado

    def _listar_processos_por_alias(
        self,
        *,
        alias: str,
        numero_processo: str | list[str] | None,
        inp: InputListarProcessosDataJud,
        paginas: Paginas | None,
        retomada: Retomada | None = None,
    ) -> pd.DataFrame:
        """Percorre o cursor do alias e junta só as páginas pedidas.

        Com ``retomada`` (a parte do alias), cada busca vai para a pasta com o
        estado do cursor depois dela; as linhas ficam na pasta, e o retorno, vazio.
        """
        coleta: ColetaPorCursor[pd.DataFrame] = _pagination.ColetaPorCursor(
            retomada, lambda frame: _parse.tabela_vazia() if frame is None else frame,
        )
        total = None if paginas is None else len(_pagination.paginas_unicas(paginas))
        ultima_pagina_contada = 0
        with tqdm(total=total, desc=f"Paginando {alias}", unit=" página", disable=total == 0) as pbar:
            try:
                # ``total_info`` e ``recebidos`` vêm do iterador: o total já validado na
                # página 1, que alimenta o diagnóstico mesmo com ``paginas`` que a pula,
                # e os hits das páginas pedidas antes desta, a mesma contagem das
                # mensagens de falha do próprio iterador.
                for current_page, api_response, total_info, recebidos, estado in self._iter_process_pages(
                    alias=alias,
                    numero_processo=numero_processo,
                    inp=inp,
                    paginas=paginas,
                    coleta=coleta,
                ):
                    if not _pagination.pagina_pedida(paginas, current_page):
                        coleta.guardar(None, estado)
                        continue
                    frame = _parse_pagina(
                        api_response,
                        mostrar_movs=inp.mostrar_movs,
                        diagnostico=_paginacao.mensagem_falha_parcial(
                            alias, current_page, recebidos, total_info,
                        ),
                    )
                    if frame.empty:
                        _paginacao.verificar_data_frame_vazio(
                            api_response, alias, current_page, recebidos, total_info,
                        )
                        logger.info(
                            "No more results for alias %s on page %d.",
                            alias,
                            current_page,
                        )
                        break
                    coleta.guardar(frame, estado)
                    # Depois do fallback, a página chega em pedaços: a barra avança no primeiro.
                    pbar.update(int(current_page != ultima_pagina_contada))
                    ultima_pagina_contada = current_page
            except ColetaParcialError as exc:
                exc.resultado = _tabelas.juntar_tabelas(coleta.guardadas, pd.DataFrame())
                raise
        coleta.concluir()
        return _tabelas.juntar_tabelas(coleta.guardadas, pd.DataFrame())

    def _buscar_pedaco(
        self, alias: str, query_payload: dict[str, Any], diagnostico: Callable[[], str],
    ) -> dict[str, Any]:
        """Uma busca do cursor; a falha de transporte sobe como coleta parcial, com o diagnóstico da página."""
        try:
            return self._buscar(alias, query_payload)
        except Exception as exc:
            if not _failures.repetir_resolve(exc):
                raise
            _paginacao.falha_pagina(diagnostico() + _paginacao.sufixo_causa(exc), exc)

    def _iter_process_pages(
        self,
        *,
        alias: str,
        numero_processo: str | list[str] | None,
        inp: InputListarProcessosDataJud,
        paginas: Paginas | None,
        coleta: ColetaPorCursor[pd.DataFrame],
    ) -> Iterator[tuple[int, dict[str, Any], TotalDaConsulta | None, int, dict[str, Any] | None]]:
        """Percorre o cursor até a última página necessária, conferindo cada busca.

        Entrega ``(página, resposta, total da página 1, hits pedidos antes desta
        busca, estado do cursor depois dela)``. Depois do fallback de
        504/timeout, a página chega em pedaços do ``size`` reduzido, cortados na
        fronteira dela, para que ``paginas`` siga contando páginas de
        ``tamanho_pagina`` (a retomada volta ao tamanho cheio). Com a pasta, a
        busca é conferida antes de entregue: a que falha não vai para a pasta e
        é pedida de novo.
        """
        if coleta.concluida:  # parte concluída numa sessão anterior
            return
        # ``recebidos`` e o total alimentam o diagnóstico do ColetaParcialError: quanto já veio
        # das páginas pedidas e quanto a consulta encontrou (``hits.total`` da página 1).
        search_after, recebidos, percorridos, total_base = _paginacao.estado_inicial(coleta.cursor)
        tamanho_pagina = inp.tamanho_pagina
        # Teto de cada busca: começa em ``tamanho_pagina`` e só cai com o fallback.
        size_maximo = tamanho_pagina
        last_page = None if paginas is None else _pagination.maior_pagina(paginas)
        current_page = percorridos // tamanho_pagina + 1
        total_info: TotalDaConsulta | None = None
        folga = 0
        intervalo = IntervaloEntrePedidos()  # entre as buscas do alias: o tempo do consumidor abate da espera
        while last_page is None or current_page <= last_page:
            logger.info("Fetching page %d for alias %s...", current_page, alias)
            size_pedido = _paginacao.size_do_pedaco(size_maximo, tamanho_pagina - percorridos % tamanho_pagina)
            query_payload = _download.build_listar_processos_payload(
                inp,
                numero_processo=numero_processo,
                tamanho_pagina=size_pedido,
                search_after=search_after,
            )
            diagnostico = functools.partial(
                _paginacao.mensagem_falha_parcial, alias, current_page, recebidos, total_info
            )
            with intervalo.pedido(self.sleep_time):
                api_response = self._buscar_pedaco(alias, query_payload, diagnostico)
            hits = _paginacao.hits_da_pagina(api_response, alias, current_page, recebidos, total_info)
            _paginacao.verificar_avanco(search_after, hits, current_page, diagnostico)
            effective_size = query_payload["size"]  # o do fallback de 504/timeout, se houve
            if total_info is None:  # primeira busca; depois do fallback, a página 1 vem em pedaços
                total_info = _paginacao.total_primeira_pagina(api_response, alias, current_page)
                total_base, folga = _paginacao.base_e_folga(total_base, total_info.value)
                pedidos = -(-(total_info.value - percorridos) // effective_size)
                _paginacao.avisar_coleta_grande(api_response, alias, total_info, pedidos, last_page)
            size_maximo = _paginacao.teto_apos_busca(size_maximo, size_pedido, effective_size)
            percorridos += len(hits)
            next_search_after = _paginacao.next_search_after(hits, alias=alias, effective_size=effective_size)
            recebidos_antes = recebidos
            if _pagination.pagina_pedida(paginas, current_page):
                recebidos += len(hits)
            proxima_pagina = percorridos // tamanho_pagina + 1
            contexto = _paginacao.FimPagina(alias, current_page, recebidos, last_page, proxima_pagina, folga)
            _paginacao.verificar_pagina_vazia(api_response, effective_size, total_info, percorridos, contexto)
            conferir = functools.partial(
                _paginacao.conferir_busca, api_response, hits, effective_size, total_info,
                (contexto, percorridos, next_search_after is None),
            )
            if coleta.na_pasta:  # antes do ``yield``: a busca que falha não vai para a pasta
                conferir()
            # Só a primeira busca da sessão, e depois das conferências: o total da resposta parcial não conta.
            coleta.observar(-(-total_info.value // tamanho_pagina), total_info.value)
            yield current_page, api_response, total_info, recebidos_antes, _paginacao.estado_do_cursor(
                next_search_after, percorridos, recebidos, total_base,
            )
            if not coleta.na_pasta:  # depois do ``yield``: o consumidor já guardou os hits válidos
                conferir()
            if next_search_after is None:
                return
            search_after = next_search_after
            current_page = proxima_pagina
