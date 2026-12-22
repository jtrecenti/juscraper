"""Raspador da API pública do DataJud (CNJ)."""
from __future__ import annotations

import functools
import logging
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from typing import TYPE_CHECKING, Any, ClassVar, NoReturn, cast

import numpy as np
import pandas as pd
import requests
from pydantic import ValidationError
from tqdm.auto import tqdm

from ...core.exceptions import ColetaParcialError, CredencialRecusadaError, RetryExhaustedError
from ...core.failures import (
    LoteDeItens,
    capturar_falha_do_item,
    descrever_erro,
    e_token_invalido,
    exemplos_do_aviso,
    repetir_resolve,
    status_http,
    texto_do_erro,
)
from ...core.http import HTTPScraper, RequestPolicy, timeout_valido
from ...core.intervalo import IntervaloEntrePedidos
from ...core.lote import ColetaPorItem, LinhasDoItem, coletar_linhas_por_item
from ...core.parse_utils import juntar_tabelas
from ...utils.cnj import clean_cnj
from ...utils.pagination import (
    ColetaPorCursor,
    Paginas,
    baixar_com_retomada,
    maior_pagina,
    pagina_pedida,
    paginas_unicas,
    tabela_da_retomada,
)
from ...utils.pagination.retomada import OpcoesDaPasta
from ...utils.params import normalize_paginas, raise_on_extra_kwargs
from .chave import anotar_chave_recusada
from .contagem import linha_da_contagem, linha_de_falha
from .download import (
    STATUS_REPETIVEIS,
    build_contar_processos_payload,
    build_listar_processos_payload,
    call_datajud_api,
)

# Import mappings for tribunal and justice aliases.
from .mappings import TRIBUNAL_TO_ALIAS, alias_do_cnj
from .paginacao import (
    _descrever_resposta_parcial,
    _falha_pagina,
    _FimPagina,
    _hits_da_pagina,
    _mensagem_falha_parcial,
    _next_search_after,
    _size_do_pedaco,
    _teto_apos_busca,
    _total_primeira_pagina,
    _verificar_avanco,
    _verificar_data_frame_vazio,
    _verificar_fim_pagina,
    _verificar_pagina_vazia,
    _verificar_resposta_parcial,
)
from .parse import COLUNAS_BUSCA_VAZIA, TotalDaConsulta, parse_datajud_api_response
from .schemas import InputContarProcessosDataJud, InputListarProcessosDataJud

if TYPE_CHECKING:
    from ...utils.pagination.retomada import Retomada

# Mapping inverso pra rotular o DataFrame devolvido por ``contar_processos``
# com a sigla do tribunal (não só o alias-índice do Elasticsearch).
ALIAS_TO_TRIBUNAL = {alias: sigla for sigla, alias in TRIBUNAL_TO_ALIAS.items()}

logger = logging.getLogger(__name__)

AliasSelection = tuple[str, str | list[str] | None]


def _group_cnjs_by_alias(numero_processo: str | list[str]) -> list[AliasSelection]:
    """Agrupa os CNJs, limpos, pelo índice Elasticsearch; o schema já recusou o número inválido ou sem alias."""
    processos_por_alias: dict[str, list[str]] = defaultdict(list)
    numeros = [numero_processo] if isinstance(numero_processo, str) else numero_processo
    for numero in numeros:
        alias = alias_do_cnj(numero)
        if alias is not None:  # o schema garante; a guarda é para o mypy
            processos_por_alias[alias].append(clean_cnj(numero))
    return list(processos_por_alias.items())


def _e_timeout_de_leitura(exc: Exception) -> bool:
    """``Timeout`` que não é de conexão: ``ConnectTimeout`` também herda de ``ConnectionError``."""
    return isinstance(exc, requests.Timeout) and not isinstance(exc, requests.ConnectionError)


def _descrever_causa(exc: Exception) -> str:
    """Resume a falha de transporte para a mensagem do erro, com o status HTTP quando houver."""
    if isinstance(exc, RetryExhaustedError):
        return f"HTTP {exc.status_code} em todas as {exc.attempts} tentativas"
    if (status := status_http(exc)) is not None:
        return f"HTTP {status}"
    if _e_timeout_de_leitura(exc):
        return "timeout"
    return descrever_erro(exc)


def _timeout_com_prazo(timeout: object) -> bool:
    """:func:`timeout_valido` sem ``None``, que desligaria o prazo de uma consulta pesada."""
    return timeout_valido(timeout, aceita_none=False)


def _aliases_nao_consultados(restantes: list[AliasSelection]) -> str | None:
    """Os aliases que :meth:`DatajudScraper.listar_processos` deixa de consultar depois do 401; sem eles, ``None``."""
    if not restantes:
        return None
    nomes = ", ".join(exemplos_do_aviso([repr(alias) for alias, _ in restantes]))
    return f"HTTP 401 (chave da API recusada): alias(es) não consultado(s): {nomes}"


DICA_TIMEOUT = (
    " Reduza o recorte (por exemplo, com data_ajuizamento_inicio/_fim) ou aumente "
    "o timeout com politica={'busca': {'timeout': ...}}."
)


def _sufixo_causa(exc: Exception) -> str:
    """Fecha a mensagem da falha de transporte com a causa e, no timeout, o que ajustar."""
    dica = DICA_TIMEOUT if _e_timeout_de_leitura(exc) else ""
    return f" Causa: {_descrever_causa(exc)}.{dica}"


def _parse_pagina(
    api_response: dict[str, Any],
    *,
    mostrar_movs: bool,
    diagnostico: str,
) -> pd.DataFrame:
    """Converte uma página; a falha sobe como coleta parcial, com a resposta parcial da página, se houver."""
    try:
        return parse_datajud_api_response(api_response, mostrar_movs=mostrar_movs)
    except Exception as exc:
        if not repetir_resolve(exc):
            raise
        partes = (diagnostico, _descrever_resposta_parcial(api_response), "Erro ao parsear a resposta.")
        raise ColetaParcialError(
            " ".join(filter(None, partes)),
            resultado=pd.DataFrame(),
            falhas=[(None, None, exc)],
        ) from exc


def _estado_inicial(cursor: object) -> tuple[list[Any] | None, int, int, int | None]:
    """``(search_after, recebidos, percorridos, total)`` de onde o cursor do alias continua.

    ``total`` é o da sessão que começou a percorrer o cursor; ``(None, 0, 0, None)`` no começo.
    """
    anterior = cast("dict[str, Any]", cursor or {})
    return (
        anterior.get("search_after"), anterior.get("recebidos", 0), anterior.get("percorridos", 0),
        anterior.get("total"),
    )


def _estado_do_cursor(
    search_after: list[Any] | None, percorridos: int, recebidos: int, total: int | None
) -> dict[str, Any] | None:
    """O cursor gravado com a busca, de onde a sessão seguinte continua; ``None`` no fim do cursor.

    Guarda também o ``total`` da sessão que começou a percorrer o cursor, de
    onde sai a folga do término prematuro (``_FimPagina.folga``). No fim, a retomada que
    encontra a última busca gravada sem o :meth:`Retomada.concluir` (a sessão
    caiu entre os dois) conclui a parte, em vez de recomeçar o cursor do início.
    """
    if search_after is None:
        return None
    return {"search_after": search_after, "percorridos": percorridos, "recebidos": recebidos, "total": total}


def _base_e_folga(total_base: int | None, total: int) -> tuple[int, int]:
    """O total da sessão que começou o cursor (``total`` no começo) e o quanto o de agora cresceu desde ela.

    O crescimento é a folga do término prematuro (``_FimPagina.folga``): o processo que entrou antes do cursor
    não aparece no percorrido; o que saiu não deixa falta.
    """
    base = total if total_base is None else total_base
    return base, max(0, total - base)


def _pagina_por_buscar(pagina: int, last_page: int | None) -> bool:
    """A página ainda está no alcance da coleta: sem ``paginas``, até o fim do cursor; com ela, até a maior pedida."""
    return last_page is None or pagina <= last_page


def _conferir_busca(
    api_response: dict[str, Any],
    hits: list[dict[str, Any]],
    effective_size: int,
    total_info: TotalDaConsulta | None,
    contexto: tuple[_FimPagina, int, bool],
) -> None:
    """Conferências da busca entregue: resposta parcial e, no fim do cursor, término prematuro.

    ``contexto`` é o da página, com os processos percorridos e se o cursor acabou nela.
    """
    fim_pagina, percorridos, fim_do_cursor = contexto
    _verificar_resposta_parcial(api_response, total_info, fim_pagina)
    if fim_do_cursor:
        _verificar_fim_pagina(hits, effective_size, total_info, percorridos, fim_pagina)


def _levantar_coleta_parcial(
    diagnosticos: list[str],
    falhas: list[tuple[str | None, str | None, Exception]],
    primeiro: ColetaParcialError,
    resultado: pd.DataFrame,
    retomada: Retomada | None,
) -> NoReturn:
    """O ``ColetaParcialError`` dos aliases, ``from`` o ``primeiro`` que falhou; com a pasta, ``resultado`` é ela."""
    mensagem = "DataJud: coleta parcial. " + "; ".join(diagnosticos)
    erro = None if retomada is None else retomada.coleta_parcial(falhas[0][2], _tabela_vazia, mensagem)
    if erro is None:
        erro = ColetaParcialError(mensagem, resultado=resultado, falhas=falhas)
    erro.falhas = falhas
    raise erro from primeiro


def _tabela_vazia() -> pd.DataFrame:
    return pd.DataFrame(columns=COLUNAS_BUSCA_VAZIA)


def _juntar_frames(frames: list[pd.DataFrame]) -> pd.DataFrame:
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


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
    INPUT_LISTAR_PROCESSOS = InputListarProcessosDataJud

    PREFIXO_DIRETORIO_TEMPORARIO = "datajud_api_"

    # Um perfil só, para ``listar_processos`` e ``contar_processos``. Os status
    # repetíveis e o retry em timeout ficam fixos: com o 504 entre os status, o
    # fallback de ``size`` descrito no Note da classe não agiria, e o retry em
    # timeout o adiaria. ``__init__`` recusa ajuste deles em vez de ignorá-lo e
    # valida os campos aceitos, cada um com a regra e a dica de
    # ``VALIDADORES_POLITICA``.
    # O 401 é o da credencial de quem usa: sai CredencialRecusadaError, que propaga em todo laço.
    credencial_de_quem_usa: ClassVar[bool] = True
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "busca": RequestPolicy(timeout=60, retryable_statuses=STATUS_REPETIVEIS),
    }
    VALIDADORES_POLITICA: ClassVar[Mapping[str, tuple[Callable[[Any], bool], str]]] = {
        "timeout": (
            _timeout_com_prazo,
            "Use um número positivo e finito de segundos ou o par (conexão, leitura).",
        ),
    }
    # Os campos além do ``timeout`` são validados pela ``RequestPolicy``.
    CAMPOS_POLITICA_SUPORTADOS: ClassVar[frozenset[str]] = frozenset(
        {"timeout", "max_retries", "base_backoff", "max_backoff", "max_retry_after"}
    )

    def __init__(
        self,
        api_key: str | None = None,
        verbose: int = 1,
        download_path: str | None = None,  # For temporary files if needed
        sleep_time: float = 0.5,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador do DataJud.

        Args:
            api_key: Chave da API pública. Default: :attr:`DEFAULT_API_KEY`,
                a chave pública do CNJ. O CNJ troca essa chave de tempos em
                tempos e publica a vigente em :data:`~juscraper.aggregators.datajud.chave.WIKI_DA_CHAVE`; com a
                chave padrão recusada (HTTP 401), passe a vigente aqui.
            verbose: Nível de log; acima de 1, loga cada requisição.
            download_path: Diretório temporário. Default: ``mkdtemp``, criado
                só se ``download_path`` for lido; o DataJud não grava nele.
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
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            politica=politica,
        )
        self.api_key = api_key or self.DEFAULT_API_KEY
        # Sem o caminho temporário no log: ler ``download_path`` criaria o
        # diretório, que o DataJud não usa.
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
            for campo, (valido, dica) in cls.VALIDADORES_POLITICA.items():
                if campo in ajuste and not valido(ajuste[campo]):
                    raise ValueError(
                        f"{campo} inválido em politica={{{nome!r}: ...}}: {ajuste[campo]!r}. {dica}"
                    )

    def contar_processos(self, **kwargs: Any) -> pd.DataFrame:
        """Conta processos no DataJud, por tribunal, sem baixar nenhum.

        Útil para medir uma coleta antes de fazê-la. Pede a contagem exata
        (``size=0`` e ``track_total_hits``).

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
        try:
            inp = InputContarProcessosDataJud(**kwargs)
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, "DatajudScraper.contar_processos()")
            raise

        target_aliases = self._resolve_aliases(
            tribunal=inp.tribunal,
            numero_processo=inp.numero_processo,
        )

        # ``_resolve_aliases`` devolve uma list[(alias, cnjs_pra_esse_alias)]
        # — segue o mesmo padrão do ``listar_processos`` para que ``numero_processo``
        # cruzando vários tribunais funcione (cada tribunal recebe só os seus CNJs).
        falhas: list[tuple[str, BaseException]] = []
        colunas = ["tribunal", "alias", "count", "relation", "error"]  # Int64: com None de falha, viraria float
        try:
            # O laço de itens comum: intervalo entre tribunais, também depois de um
            # que falhou, e o motivo que encerra deixa os seguintes sem pedido.
            return coletar_linhas_por_item(
                target_aliases,
                ColetaPorItem(
                    LoteDeItens(
                        lambda selecao: self._contar_alias(inp, selecao, falhas),
                        lambda selecao, motivo: LinhasDoItem(
                            [linha_de_falha(ALIAS_TO_TRIBUNAL.get(selecao[0], ""), selecao[0], motivo, "sem pedido")],
                            motivo,
                        ),
                        sleep_time=self.sleep_time,
                    ),
                    lambda linhas: pd.DataFrame(linhas, columns=colunas).astype({"count": "Int64"}),
                ),
            )
        except CredencialRecusadaError as exc:
            anotar_chave_recusada(exc, falhas, "contagem(ns) de tribunal", chave_padrao=self._usa_chave_padrao)
            raise

    def _contar_alias(
        self, inp: InputContarProcessosDataJud, selecao: AliasSelection, falhas: list[tuple[str, BaseException]]
    ) -> LinhasDoItem:
        """A contagem de um alias; a falha vira a linha dele, com o motivo, e entra em ``falhas``.

        O destino de cada falha é o de :func:`~juscraper.core.failures.destino_da_falha`.
        """
        alias, cnjs = selecao
        tribunal_sigla = ALIAS_TO_TRIBUNAL.get(alias, "")
        with capturar_falha_do_item() as falha:
            api_response = self._buscar(alias, build_contar_processos_payload(inp, numero_processo=cnjs))
            return LinhasDoItem([linha_da_contagem(tribunal_sigla, alias, api_response)], None)
        falhas.append((alias, falha.exc))
        return LinhasDoItem([linha_de_falha(tribunal_sigla, alias, falha.motivo, falha.exc)], falha.motivo)

    def _buscar(self, alias: str, query_payload: dict[str, Any]) -> dict[str, Any]:
        """Busca no alias pelo perfil ``"busca"``; falhas sobem como em :func:`call_datajud_api`."""
        return call_datajud_api(scraper=self, alias=alias, query_payload=query_payload)

    def _resolve_aliases(
        self,
        *,
        tribunal: str | None,
        numero_processo: str | list[str] | None,
    ) -> list[AliasSelection]:
        """Determina lista de ``(alias, cnjs_para_esse_alias)``.

        Mesma lógica usada por :meth:`listar_processos` — extraída pra ser
        reutilizada por :meth:`contar_processos` sem duplicar código.
        """
        if tribunal:
            return [(TRIBUNAL_TO_ALIAS[tribunal.upper()], numero_processo)]
        # O schema exige ``tribunal`` ou ``numero_processo`` e recusa a sigla sem alias.
        return _group_cnjs_by_alias(numero_processo or [])

    def listar_processos(
        self,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Lista processos do DataJud via API pública do CNJ.

        O índice sai de ``tribunal`` ou dos dígitos de ``numero_processo``, que
        pode cruzar tribunais. As datas vão a ``dataAjuizamento`` nas duas formas
        que os tribunais gravam (ISO e ``AAAAMMDDhhmmss``).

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
            Uma linha por processo, com o ``_source`` do Elasticsearch em camelCase.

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
        paginas_norm = normalize_paginas(paginas)
        try:
            inp = InputListarProcessosDataJud(paginas=paginas_norm, **kwargs)
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, "DatajudScraper.listar_processos()")
            raise
        aliases = self._resolve_aliases(
            tribunal=inp.tribunal,
            numero_processo=inp.numero_processo,
        )
        coletado = baixar_com_retomada(
            inp,
            tribunal="DataJud",
            metodo="listar_processos",
            opcoes=OpcoesDaPasta(unidade="cursor"),
            baixar=lambda retomada: self._listar_aliases(aliases, inp, inp.paginas_normalizadas, retomada),
        )
        if isinstance(coletado, str):
            return tabela_da_retomada(
                coletado, lambda _: _tabela_vazia(), tribunal="DataJud", metodo="listar_processos",
            )
        return coletado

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
                if e_token_invalido(exc):  # A chave inválida recusa todos os aliases.
                    anotar_chave_recusada(
                        exc,
                        parciais,
                        "coleta(s) de alias",
                        chave_padrao=self._usa_chave_padrao,
                        nao_consultados=_aliases_nao_consultados(aliases[posicao + 1:]),
                    )
                raise
            frames.append(frame)

        resultado = juntar_tabelas(frames, _tabela_vazia())
        falhas = [falha for _, parcial in parciais for falha in parcial.falhas]
        if falhas:  # o ``__cause__`` do erro da coleta é o primeiro parcial
            diagnosticos = [texto_do_erro(parcial) for _, parcial in parciais]
            _levantar_coleta_parcial(diagnosticos, falhas, parciais[0][1], resultado, retomada)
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
        coleta: ColetaPorCursor[pd.DataFrame] = ColetaPorCursor(
            retomada, lambda frame: _tabela_vazia() if frame is None else frame,
        )
        total = None if paginas is None else len(paginas_unicas(paginas))
        pbar = tqdm(
            total=total,
            desc=f"Paginando {alias}",
            unit=" página",
            disable=total == 0,
        )
        ultima_pagina_contada = 0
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
                if not pagina_pedida(paginas, current_page):
                    coleta.guardar(None, estado)
                    continue
                frame = _parse_pagina(
                    api_response,
                    mostrar_movs=inp.mostrar_movs,
                    diagnostico=_mensagem_falha_parcial(
                        alias, current_page, recebidos, total_info,
                    ),
                )
                if frame.empty:
                    _verificar_data_frame_vazio(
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
            exc.resultado = _juntar_frames(coleta.guardadas)
            raise
        finally:
            pbar.close()
        coleta.concluir()
        return _juntar_frames(coleta.guardadas)

    def _buscar_pedaco(
        self, alias: str, query_payload: dict[str, Any], diagnostico: Callable[[], str],
    ) -> dict[str, Any]:
        """Uma busca do cursor; a falha de transporte sobe como coleta parcial, com o diagnóstico da página."""
        try:
            return self._buscar(alias, query_payload)
        except Exception as exc:
            if not repetir_resolve(exc):
                raise
            _falha_pagina(diagnostico() + _sufixo_causa(exc), exc)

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
        search_after, recebidos, percorridos, total_base = _estado_inicial(coleta.cursor)
        tamanho_pagina = inp.tamanho_pagina
        # Teto de cada busca: começa em ``tamanho_pagina`` e só cai com o fallback.
        size_maximo = tamanho_pagina
        last_page = None if paginas is None else maior_pagina(paginas)
        current_page = percorridos // tamanho_pagina + 1
        total_info: TotalDaConsulta | None = None
        folga = 0
        intervalo = IntervaloEntrePedidos()  # entre as buscas do alias: o tempo do consumidor abate da espera
        while _pagina_por_buscar(current_page, last_page):
            logger.info("Fetching page %d for alias %s...", current_page, alias)
            size_pedido = _size_do_pedaco(size_maximo, tamanho_pagina - percorridos % tamanho_pagina)
            query_payload = build_listar_processos_payload(
                inp,
                numero_processo=numero_processo,
                tamanho_pagina=size_pedido,
                search_after=search_after,
            )
            diagnostico = functools.partial(_mensagem_falha_parcial, alias, current_page, recebidos, total_info)
            with intervalo.pedido(self.sleep_time):
                api_response = self._buscar_pedaco(alias, query_payload, diagnostico)
            hits = _hits_da_pagina(api_response, alias, current_page, recebidos, total_info)
            _verificar_avanco(search_after, hits, current_page, diagnostico)
            if total_info is None:  # primeira busca; depois do fallback, a página 1 vem em pedaços
                total_info = _total_primeira_pagina(api_response, alias, current_page)
                total_base, folga = _base_e_folga(total_base, total_info.value)
            effective_size = query_payload["size"]
            size_maximo = _teto_apos_busca(size_maximo, size_pedido, effective_size)
            percorridos += len(hits)
            next_search_after = _next_search_after(hits, alias=alias, effective_size=effective_size)
            recebidos_antes = recebidos
            if pagina_pedida(paginas, current_page):
                recebidos += len(hits)
            proxima_pagina = percorridos // tamanho_pagina + 1
            contexto = _FimPagina(alias, current_page, recebidos, last_page, proxima_pagina, folga)
            _verificar_pagina_vazia(api_response, effective_size, total_info, percorridos, contexto)
            conferir = functools.partial(
                _conferir_busca, api_response, hits, effective_size, total_info,
                (contexto, percorridos, next_search_after is None),
            )
            if coleta.na_pasta:  # antes do ``yield``: a busca que falha não vai para a pasta
                conferir()
            # Só a primeira busca da sessão, e depois das conferências: o total da resposta parcial não conta.
            coleta.observar(-(-total_info.value // tamanho_pagina), total_info.value)
            yield current_page, api_response, total_info, recebidos_antes, _estado_do_cursor(
                next_search_after, percorridos, recebidos, total_base,
            )
            if not coleta.na_pasta:  # depois do ``yield``: o consumidor já guardou os hits válidos
                conferir()
            if next_search_after is None:
                return
            search_after = next_search_after
            current_page = proxima_pagina
