"""HTTPScraper — base com session compartilhada e retry exponencial.

Camada entre :class:`BaseScraper` e os scrapers concretos. Centraliza:

* :func:`nova_sessao`, a sessão de todo pedido do pacote (:class:`SessaoComPrazo`,
  com prazo total e recusa da compressão que o urllib3 não descomprime).
* ``_request_with_retry``, com backoff exponencial e ``Retry-After`` numérico.
* :class:`RequestPolicy`, em perfis nomeados que cada scraper declara em
  ``perfis_http`` e o usuário ajusta com ``politica=``.

Uso interno; não exportado em ``juscraper.__init__``.
"""
from __future__ import annotations

import logging
import math
import numbers
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, replace
from importlib.metadata import version
from typing import Any, ClassVar, Protocol, TypeAlias, TypeVar

import numpy as np
import requests
from requests.adapters import BaseAdapter
from requests.structures import CaseInsensitiveDict
from urllib3.exceptions import ProtocolError
from urllib3.response import HTTPResponse

from juscraper.core.base import BaseScraper, recusar_argumentos_desconhecidos
from juscraper.core.exceptions import (
    CredencialRecusadaError,
    InvalidJSONResponseError,
    PrazoTotalEsgotadoError,
    RetryExhaustedError,
    _RecriaSemInit,
)
from juscraper.core.failures import MOTIVO_COMPRESSAO_NAO_SUPORTADA, STATUS_TOKEN_INVALIDO, ErroComMotivo
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.thread_interrompivel import PrazoDoWorkerEsgotadoError, rodar_em_thread_interrompivel

logger = logging.getLogger("juscraper.core.http")

RETRYABLE_STATUSES: frozenset[int] = frozenset({403, 429, 500, 502, 503, 504})
"""Status codes que disparam retry com backoff exponencial.

O ``403`` entra porque WAFs (como o do eSAJ) o devolvem de forma intermitente;
o 403 permanente acaba em ``RetryExhaustedError``. O raspador em que 403 nega o
recurso (ex.: PDPJ) declara perfis com ``retryable_statuses`` sem ele."""


def numero_positivo(valor: object) -> bool:
    """Diz se ``valor`` é número real positivo e finito (numpy incluso); ``bool`` fica de fora."""
    if isinstance(valor, bool) or not isinstance(valor, numbers.Real):
        return False
    # ``isfinite`` barra ``inf``, que passaria em ``> 0`` e faria o ``requests``
    # levantar ``OverflowError`` só na hora da requisição. O ``float`` levanta
    # ``OverflowError`` para inteiro que não cabe nele, e esse valor é recusado
    # do mesmo jeito.
    try:
        como_float = float(valor)
    except OverflowError:
        return False
    return math.isfinite(como_float) and como_float > 0


def timeout_valido(valor: object, *, aceita_none: bool = True) -> bool:
    """Diz se ``valor`` é um ``timeout`` que o ``requests`` aplica como prazo.

    Vale número positivo e finito de segundos ou o par ``(conexão, leitura)``,
    em tupla ou lista. ``None``, sozinho ou num lado do par, desliga o prazo no
    ``requests``; ``aceita_none=False`` o recusa para quem não pode esperar
    indefinidamente.
    """
    def _parte_valida(parte: object) -> bool:
        return (aceita_none and parte is None) or numero_positivo(parte)

    if isinstance(valor, (list, tuple)):
        return len(valor) == 2 and all(_parte_valida(parte) for parte in valor)
    return _parte_valida(valor)


_T = TypeVar("_T")

USER_AGENT_DO_JUSCRAPER = f"juscraper/{version('juscraper')} (https://github.com/jtrecenti/juscraper)"
"""O ``User-Agent`` da sessão de todo raspador (:class:`HTTPScraper`); o de navegador é o de :mod:`.waf`."""


def timeout_em_tupla(valor: _T | list[float]) -> _T | tuple[float, float]:
    """``valor`` com o par ``(conexão, leitura)`` em lista convertido em tupla; o resto volta como veio."""
    return (valor[0], valor[1]) if isinstance(valor, list) else valor


LEITURAS_NO_PRAZO_TOTAL = 4
"""Quantos prazos de leitura do ``timeout`` cabem no prazo total do pedido, depois do de conexão."""


def prazo_total(timeout: object) -> float | None:
    """O prazo de relógio do pedido inteiro com ``timeout``: a conexão mais quatro leituras.

    O ``timeout`` do ``requests`` limita cada leitura do socket, e não o
    pedido, que o servidor a conta-gotas prende o quanto quiser.
    ``timeout=30`` dá 150 s, e ``(10, 120)`` dá 490 s. ``None`` (sozinho ou
    num lado do par) e valor inválido não têm prazo total.
    """
    if not timeout_valido(timeout, aceita_none=False):
        return None
    conexao, leitura = timeout if isinstance(timeout, (tuple, list)) else (timeout, timeout)
    return float(conexao) + LEITURAS_NO_PRAZO_TOTAL * float(leitura)


VAZAO_MINIMA_DO_CORPO = 32 * 1024
"""Bytes por segundo do corpo que mantêm o pedido vivo além do prazo total (cada pedaço o estende)."""

_PEDACO_DO_CORPO = 64 * 1024


class _PrazoDoPedido:
    """O prazo total de um pedido em curso: o instante-limite (``time.monotonic``), que o corpo estende."""

    def __init__(self, prazo: float) -> None:
        self.prazo = prazo
        self.limite = time.monotonic() + prazo

    def estender(self, recebidos: int) -> None:
        self.limite += recebidos / VAZAO_MINIMA_DO_CORPO


class _PedidosEmCurso(threading.local):
    """O :class:`_PrazoDoPedido` em curso na thread, por ``id`` da :class:`SessaoComPrazo`."""

    def __init__(self) -> None:
        self.por_sessao: dict[int, _PrazoDoPedido] = {}


_PEDIDOS_EM_CURSO = _PedidosEmCurso()


class SessaoComPrazo(requests.Session):
    """``requests.Session`` cujo pedido com ``timeout`` tem também o prazo total de :func:`prazo_total`.

    Criada por :func:`nova_sessao`. O prazo cobre o pedido inteiro, com os
    redirecionamentos; o corpo que chega a :data:`VAZAO_MINIMA_DO_CORPO` ou
    mais o estende. Esgotado, levanta
    :class:`~juscraper.core.exceptions.PrazoTotalEsgotadoError`, um
    ``requests.Timeout``. Sem ``timeout``, não há prazo.

    O adapter roda numa thread (:func:`rodar_em_thread_interrompivel`); o
    adapter que já limita o pedido inteiro declara ``limita_o_pedido_inteiro``
    e pede na thread de quem chama.
    """

    def send(self, request: requests.PreparedRequest, **kwargs: Any) -> requests.Response:
        """Envia ``request``; o redirecionamento, que volta aqui, usa o prazo que sobrou do primeiro pedido."""
        prazos = _PEDIDOS_EM_CURSO.por_sessao
        prazo = prazo_total(kwargs.get("timeout"))
        if prazo is None or id(self) in prazos:
            return super().send(request, **kwargs)
        prazos[id(self)] = _PrazoDoPedido(prazo)
        try:
            return super().send(request, **kwargs)
        finally:
            del prazos[id(self)]

    def get_adapter(self, url: str) -> BaseAdapter:
        """O adapter de ``url``; durante um pedido com prazo, embrulhado em :class:`_AdapterNoPrazo`."""
        adapter = super().get_adapter(url)
        prazo = _PEDIDOS_EM_CURSO.por_sessao.get(id(self))
        if prazo is None or getattr(adapter, "limita_o_pedido_inteiro", False):
            return adapter
        return _AdapterNoPrazo(adapter, prazo)


class _AdapterNoPrazo(BaseAdapter):
    """O adapter de um pedido de :class:`SessaoComPrazo`, rodado numa thread até o fim do prazo."""

    def __init__(self, adapter: BaseAdapter, prazo: _PrazoDoPedido) -> None:
        super().__init__()
        self._adapter = adapter
        self._prazo = prazo

    def send(self, request: requests.PreparedRequest, *_args: object, **kwargs: Any) -> requests.Response:
        """O ``send`` do adapter com o corpo lido, ou :class:`PrazoTotalEsgotadoError` no fim do prazo."""
        abandonado = threading.Event()

        def pedir() -> requests.Response:
            resposta = self._adapter.send(request, **kwargs)
            try:
                if not kwargs.get("stream"):
                    # O gancho de nova_sessao roda no Session.send, depois do corpo lido aqui: a compressão que o
                    # urllib3 não descomprime sairia ContentDecodingError na leitura, e não o erro que diz o que
                    # instalar. O gancho, que roda de novo depois, não acha mais nada.
                    conferir_compressao(resposta)
                    self._ler_o_corpo(resposta, abandonado)
            finally:
                if abandonado.is_set():
                    resposta.close()
            return resposta

        # O redirecionamento que chega com o prazo já esgotado nem abre a thread.
        if self._prazo.limite <= time.monotonic():
            raise self._esgotado(request, kwargs.get("timeout"))
        try:
            return rodar_em_thread_interrompivel(
                pedir, nome="pedido", ao_interromper=abandonado.set, ate=lambda: self._prazo.limite
            )
        except PrazoDoWorkerEsgotadoError:
            raise self._esgotado(request, kwargs.get("timeout")) from None

    def _esgotado(self, request: requests.PreparedRequest, timeout: object) -> PrazoTotalEsgotadoError:
        return PrazoTotalEsgotadoError(
            f"O pedido {request.method} {request.url} passou do prazo total de {self._prazo.prazo:g} s, "
            f"a conexão mais {LEITURAS_NO_PRAZO_TOTAL} leituras do timeout {timeout!r}, "
            f"sem o corpo chegar a {VAZAO_MINIMA_DO_CORPO // 1024} KB/s; "
            "o servidor mandava a resposta aos poucos ou a segurava.",
            request=request,
        )

    def _ler_o_corpo(self, resposta: requests.Response, abandonado: threading.Event) -> None:
        """Lê o corpo em pedaços, cada um estendendo o prazo, e o guarda onde o ``.content`` o lê.

        O corpo já guardado fica como está; o pedido abandonado para no pedaço seguinte.
        """
        # pylint: disable=protected-access  # o requests não tem API pública para gravar o corpo lido
        if isinstance(resposta._content, bytes):  # noqa: SLF001 - o corpo guardado do requests
            return
        pedacos = []
        for pedaco in resposta.iter_content(_PEDACO_DO_CORPO):
            if abandonado.is_set():
                return
            pedacos.append(pedaco)
            self._prazo.estender(len(pedaco))
        resposta._content = b"".join(pedacos)  # noqa: SLF001 - o requests não tem API para gravá-lo

    def close(self) -> None:
        """Não fecha nada: o adapter embrulhado é o da sessão, que o fecha com ela."""


def _max_retries_valido(valor: object) -> bool:
    """Diz se ``valor`` é inteiro >= 1, inclusive do numpy; ``bool`` fica de fora."""
    return not isinstance(valor, bool) and isinstance(valor, numbers.Integral) and int(valor) >= 1


_ERROS_DE_CONEXAO: tuple[type[requests.RequestException], ...] = (
    requests.ConnectionError,
    requests.exceptions.ChunkedEncodingError,
)
"""Falhas que ``RequestPolicy.retry_on_connection_error`` retenta."""

ERROS_DE_REDE: tuple[type[requests.RequestException], ...] = (*_ERROS_DE_CONEXAO, requests.Timeout)
"""Falhas de rede que ``HTTPScraper._send_once`` submete à política; o eSAJ as repete nos laços próprios."""


def conexao_fechada_pelo_servidor(exc: requests.RequestException) -> bool:
    """Diz se ``exc`` é a conexão que o servidor fechou antes de responder ao pedido.

    É a corrida do keep-alive: a causa é ``ConnectionResetError`` ou
    ``BrokenPipeError``, direta ou dentro do ``ProtocolError`` do urllib3.
    Host fora do ar, conexão recusada, prazo de conexão (``MaxRetryError``) e
    queda no meio do corpo (``ChunkedEncodingError``) ficam de fora.
    """
    if not isinstance(exc, requests.ConnectionError) or not exc.args:
        return False
    causa = exc.args[0]
    if isinstance(causa, ProtocolError) and len(causa.args) > 1:
        causa = causa.args[1]
    # ``RemoteDisconnected`` herda de ``ConnectionResetError``.
    return isinstance(causa, (ConnectionResetError, BrokenPipeError))


def _pedir_de_novo_se_a_conexao_caiu(
    sess: requests.Session, method: str, url: str, kwargs: dict[str, Any],
) -> requests.Response:
    """``sess.request``, repetido uma vez, na hora, se o GET ou HEAD caiu com a conexão fechada pelo servidor.

    Não gasta tentativa da política: a segunda queda seguida sobe ao ``_send_once``.
    """
    try:
        return sess.request(method, url, **kwargs)
    except requests.ConnectionError as exc:
        if method.upper() not in {"GET", "HEAD"} or not conexao_fechada_pelo_servidor(exc):
            raise
        logger.info("Conexão fechada pelo servidor em %s %s (%s). Repetindo o pedido.", method, url, exc)
    return sess.request(method, url, **kwargs)


_COMO_DESCOMPRIMIR: dict[str, str] = {
    "br": "pip install 'urllib3[brotli]'",
    "zstd": "pip install -U 'urllib3[zstd]'",
}
"""O comando que faz o urllib3 descomprimir cada codificação (o urllib3 1.x não descomprime ``zstd``)."""

_COMPRESSOES: frozenset[str] = frozenset({
    "aes128gcm", "br", "compress", "dcb", "dcz", "deflate", "exi", "gzip", "pack200-gzip", "x-compress", "x-gzip",
    "zstd",
})
"""As *content codings* da IANA, menos ``identity``; valor fora delas (``UTF-8``, ``none``) não é recusado."""


class CompressaoNaoSuportadaError(_RecriaSemInit, ErroComMotivo):
    """A resposta veio comprimida numa codificação que o urllib3 instalado não descomprime.

    Sem ela, o urllib3 entregaria o corpo comprimido cru (``br`` sem o
    brotli, ``zstd`` sem suporte) e o parser falharia sem dizer a causa.
    Medição de 18/12/2026: nenhum portal que recebia ``br`` respondia com ele, mas o servidor pode
    mandá-lo só em parte dos pedidos (a consulta pública do ``cpopg`` do TJPE respondia sem compressão).
    Levantada por :func:`conferir_compressao`; vira a linha
    :data:`~juscraper.core.failures.MOTIVO_COMPRESSAO_NAO_SUPORTADA`. Não é
    ``requests.RequestException``, e não é repetida.

    Attributes:
        url: Endereço da resposta.
        content_encoding: O cabeçalho ``Content-Encoding`` como veio.
        nao_suportadas: As codificações do cabeçalho que o urllib3 instalado
            não descomprime, em minúsculas.
    """

    motivo = MOTIVO_COMPRESSAO_NAO_SUPORTADA

    def __init__(self, url: str, content_encoding: str, nao_suportadas: tuple[str, ...]) -> None:
        """Guarda a resposta recusada e diz, na mensagem, o que instalar; argumentos em ``Attributes``."""
        self.url = url
        self.content_encoding = content_encoding
        self.nao_suportadas = nao_suportadas
        como = [
            f"{codificacao}: {_COMO_DESCOMPRIMIR.get(codificacao, 'nenhum pacote do urllib3 a descomprime')}"
            for codificacao in nao_suportadas
        ]
        super().__init__(
            f"A resposta de {url} veio comprimida (Content-Encoding {content_encoding!r}) numa codificação que "
            f"o urllib3 instalado não descomprime; o corpo não foi lido. {'; '.join(como)}."
        )


def conferir_compressao(resp: requests.Response, *_args: object, **_kwargs: object) -> None:
    """Gancho ``response`` da sessão: recusa a resposta cuja compressão o urllib3 instalado não descomprime.

    Compara cada compressão do ``Content-Encoding`` com
    ``HTTPResponse.CONTENT_DECODERS`` do urllib3. Só confere a resposta 2xx
    com corpo (não ``HEAD`` nem 204); o status de erro fica com quem o trata.

    Raises:
        CompressaoNaoSuportadaError: Alguma codificação do cabeçalho não é
            descomprimida; a resposta é fechada sem ler o corpo.
    """
    content_encoding = resp.headers.get("Content-Encoding")
    if not content_encoding:
        return
    if resp.request.method == "HEAD" or resp.status_code == 204 or not 200 <= resp.status_code < 300:
        return
    codificacoes = (parte.strip() for parte in content_encoding.lower().split(","))
    nao_suportadas = tuple(
        codificacao for codificacao in codificacoes
        if codificacao in _COMPRESSOES and codificacao not in HTTPResponse.CONTENT_DECODERS
    )
    if nao_suportadas:
        resp.close()
        raise CompressaoNaoSuportadaError(resp.url, content_encoding, nao_suportadas)


def nova_sessao() -> requests.Session:
    """Uma :class:`SessaoComPrazo` com o gancho :func:`conferir_compressao`: toda sessão do pacote nasce aqui.

    O gancho e o prazo total valem para todo pedido da sessão, também os que
    não passam por ``HTTPScraper._request_with_retry``.
    """
    sessao = SessaoComPrazo()
    sessao.hooks["response"].append(conferir_compressao)
    return sessao


class RaspadorHTTP(Protocol):
    """Contrato estrutural do raspador HTTP aceito por :func:`requisitar_pelo_raspador`."""

    @property
    def _request_with_retry(self) -> RequestFn:
        """Executa uma requisição HTTP com retry exponencial."""


def requisitar_pelo_raspador(scraper: RaspadorHTTP) -> RequestFn:
    """O ``_request_with_retry`` de ``scraper``, para o módulo do pacote que baixa por um raspador recebido.

    O código dos raspadores chama ``self._request_with_retry``; um ``download.py``
    que recebe o raspador por argumento passa por aqui, e a exceção ao acesso a
    membro privado fica neste ponto só. O método é lido a cada chamada, então
    quem troca ``_request_with_retry`` no raspador (``patch.object``) continua
    valendo.
    """
    return scraper._request_with_retry  # noqa: SLF001 - único acesso (#201)  # pylint: disable=protected-access


@dataclass(frozen=True)
class RequestPolicy:
    """Política de requisição usada por ``HTTPScraper._request_with_retry``.

    ``retry_on_timeout`` e ``retry_on_connection_error`` ficam desligados no
    padrão: o pedido que estourou o prazo pode ter chegado ao servidor, e
    repetir um POST que guarda estado na sessão pode duplicar o efeito. O
    kwarg de mesmo nome passado na chamada vence o campo da política.

    Attributes:
        timeout: Repassado a ``session.request`` quando a chamada não traz
            ``timeout=`` (default 60 s). Segundos ou o par ``(conexão,
            leitura)``, por leitura do socket; o pedido inteiro tem o prazo de
            :func:`prazo_total`. ``None`` deixa o pedido sem prazo.
        max_retries: Número máximo de tentativas, inclusive a primeira (default 3).
        base_backoff: Base do backoff ``base_backoff ** tentativa`` (default 2.0).
        max_backoff: Teto, em segundos, da espera do backoff (default 300).
        max_retry_after: Teto, em segundos, da espera pedida pelo
            ``Retry-After`` numérico do servidor (default 300).
        retryable_statuses: Status HTTP que disparam nova tentativa
            (default :data:`RETRYABLE_STATUSES`).
        retry_on_timeout: Retenta ``requests.Timeout`` de leitura.
        retry_on_connection_error: Retenta ``requests.ConnectionError`` e
            ``ChunkedEncodingError``; inclui ``ConnectTimeout``.
        expect_json: Exige corpo JSON nas respostas com status < 400; ver
            ``HTTPScraper._request_with_retry``.
    """

    timeout: float | tuple[float, float] | None = 60.0
    max_retries: int | np.integer = 3
    base_backoff: float = 2.0
    max_backoff: float = 300.0
    max_retry_after: float = 300.0
    retryable_statuses: frozenset[int] = RETRYABLE_STATUSES
    retry_on_timeout: bool = False
    retry_on_connection_error: bool = False
    expect_json: bool = False

    def __post_init__(self) -> None:
        """Valida os campos (``ValueError``) e congela ``retryable_statuses`` e ``timeout``."""
        if not _max_retries_valido(self.max_retries):
            raise ValueError(f"max_retries deve ser um inteiro >= 1, recebido {self.max_retries!r}")
        for campo in ("base_backoff", "max_backoff", "max_retry_after"):
            valor = getattr(self, campo)
            if not numero_positivo(valor):
                raise ValueError(f"{campo} deve ser um número positivo e finito, recebido {valor!r}")
        if not isinstance(self.expect_json, bool):
            raise ValueError(  # noqa: TRY004 - toda política inválida sai como ValueError
                f"expect_json deve ser bool, recebido {self.expect_json!r}"
            )
        if not timeout_valido(self.timeout):
            raise ValueError(
                "timeout deve ser None, um número positivo e finito de segundos ou o par "
                f"(conexão, leitura), recebido {self.timeout!r}"
            )
        object.__setattr__(self, "timeout", timeout_em_tupla(self.timeout))
        # Aceita set/list vindos de ``politica=`` sem deixar a política mutável.
        object.__setattr__(self, "retryable_statuses", frozenset(self.retryable_statuses))

    def espera(self, tentativa: int) -> float:
        """Segundos de backoff depois da ``tentativa``: ``base_backoff ** tentativa``, até ``max_backoff``."""
        try:
            exponencial = float(self.base_backoff) ** tentativa
        except OverflowError:
            exponencial = math.inf
        return min(exponencial, float(self.max_backoff))

    def retries_network_error(self, exc: requests.RequestException) -> bool:
        """Diz se ``exc`` (timeout ou erro de conexão) merece nova tentativa; ``ConnectTimeout`` conta como conexão."""
        if isinstance(exc, _ERROS_DE_CONEXAO):
            return self.retry_on_connection_error
        return self.retry_on_timeout


DEFAULT_POLICY = RequestPolicy()
"""Política das chamadas sem ``perfil=``: os defaults de :class:`RequestPolicy`, com ``timeout`` de 60 s."""

_POLICY_FIELDS: frozenset[str] = frozenset(f.name for f in fields(RequestPolicy))

RequestFn: TypeAlias = Callable[..., requests.Response]
"""Tipo do callable bound do ``HTTPScraper._request_with_retry``, repassado aos módulos de download.

Centraliza retry e ``raise_for_status`` sem expor a ``session`` do client;
argumentos e garantias da resposta em ``HTTPScraper._request_with_retry``.
``Callable`` e não ``Protocol`` porque o mypy não casa os keyword args
nomeados do bound method com ``**kwargs: Any``."""


class HTTPScraper(BaseScraper):
    """Base para scrapers que fazem requisições HTTP.

    Subclasses declaram perfis de requisição em ``perfis_http`` (por exemplo,
    ``{"listagem": RequestPolicy(...), "documento": RequestPolicy(...)}``) e
    escolhem o perfil por chamada com ``_request_with_retry(..., perfil=...)``.
    O usuário ajusta campos de um perfil no construtor com ``politica=``. Os
    headers de cada perfil vão em ``headers_por_perfil``, que o core põe em todo pedido do
    perfil por cima dos da sessão; o ``headers=`` da chamada, só daquele pedido, vence o do perfil.

    O raspador que pede com a credencial de quem usa (DataJud, PDPJ, JusBR)
    liga ``credencial_de_quem_usa``: o HTTP 401 dele sai
    :class:`~juscraper.core.exceptions.CredencialRecusadaError`, que propaga
    em todo laço. Nos demais, o 401 sai ``requests.HTTPError``.
    """

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {}
    headers_por_perfil: ClassVar[Mapping[str, Mapping[str, str]]] = {}
    credencial_de_quem_usa: ClassVar[bool] = False

    def __init__(
        self,
        tribunal_name: str = "",
        *,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
        **kwargs: Any,
    ) -> None:
        """Cria a sessão HTTP e resolve os perfis de requisição.

        Args:
            tribunal_name: Sigla do tribunal; vazio usa o nome da classe.
            verbose: Nível de log; ``0`` silencia as mensagens informativas.
            download_path: Pasta dos arquivos baixados; com ``None``, uma pasta
                temporária é criada no primeiro uso.
            sleep_time: Pausa, em segundos, entre requisições sucessivas.
            politica: Ajustes por campo dos perfis de ``perfis_http``, como
                ``{"cjsg": {"timeout": 60}}``.
            **kwargs: Não aceita outros nomes; qualquer um levanta ``TypeError``,
                que orienta a usar ``politica`` quando o nome é de tentativa ou prazo.
        """
        de_politica = self.perfis_http and _POLICY_FIELDS.intersection(kwargs)
        recusar_argumentos_desconhecidos(
            type(self), kwargs, " Tentativas e prazos são ajustados por perfil, com politica=." if de_politica else "",
        )
        super().__init__(tribunal_name or type(self).__name__)
        self._perfis_http = self._merge_politica(politica)
        self.session = nova_sessao()
        self.session.headers.update({
            "User-Agent": USER_AGENT_DO_JUSCRAPER,
        })
        self._configure_session(self.session)
        self.set_verbose(verbose)
        self.set_download_path(download_path)
        self.sleep_time = sleep_time
        self._intervalo = IntervaloEntrePedidos()

    @property
    def intervalo_entre_pedidos(self) -> IntervaloEntrePedidos:
        """O intervalo que separa a ``sleep_time`` ou mais os pedidos da instância ao portal.

        Um por instância, compartilhado entre threads; usado em
        ``with ....pedido(self.sleep_time):``; a subclasse não cria o seu.
        """
        return self._intervalo

    @classmethod
    def _merge_politica(
        cls, politica: Mapping[str, Mapping[str, Any]] | None
    ) -> dict[str, RequestPolicy]:
        """Aplica os ajustes de ``politica=`` sobre os perfis declarados.

        A mescla é por campo: o perfil ajustado mantém o que o scraper declarou
        e não foi passado.

        Raises:
            ValueError: Se o scraper não declara perfis ou se um perfil ou
                campo é desconhecido.
        """
        perfis = dict(cls.perfis_http)
        if politica is None:
            return perfis
        if not perfis:
            raise ValueError(f"{cls.__name__} não declara perfis HTTP; politica= não se aplica.")
        for nome, ajuste in politica.items():
            if nome not in perfis:
                raise ValueError(
                    f"Perfil HTTP desconhecido em {cls.__name__}: {nome!r}. Perfis declarados: {sorted(perfis)}."
                )
            if not isinstance(ajuste, Mapping):
                raise ValueError(  # noqa: TRY004 - toda política inválida sai como ValueError
                    f"Ajuste do perfil {nome!r} deve ser um dict de campos, recebido {type(ajuste).__name__}."
                )
            desconhecidos = set(ajuste) - _POLICY_FIELDS
            if desconhecidos:
                raise ValueError(
                    f"Campo(s) de política desconhecido(s) no perfil {nome!r}: {sorted(desconhecidos)}. "
                    f"Campos aceitos: {sorted(_POLICY_FIELDS)}."
                )
            perfis[nome] = replace(perfis[nome], **ajuste)
        return perfis

    def _resolve_policy(
        self,
        perfil: str | None,
        max_retries: int | np.integer | None,
        base_backoff: float | None,
        *,
        expect_json: bool | None,
    ) -> RequestPolicy:
        """Política efetiva da chamada: perfil (ou default) com os kwargs explícitos por cima."""
        if perfil is None:
            policy = DEFAULT_POLICY
        elif perfil in self._perfis_http:
            policy = self._perfis_http[perfil]
        else:
            raise ValueError(
                f"Perfil HTTP desconhecido em {type(self).__name__}: {perfil!r}. "
                f"Perfis declarados: {sorted(self._perfis_http)}."
            )
        # Um ``replace`` só, que valida os kwargs juntos; nenhum sem kwarg explícito.
        explicitos: dict[str, Any] = {
            "max_retries": max_retries, "base_backoff": base_backoff, "expect_json": expect_json,
        }
        ajustes = {campo: valor for campo, valor in explicitos.items() if valor is not None}
        return replace(policy, **ajustes) if ajustes else policy

    @staticmethod
    def _send_once(  # noqa: PLR0913 - espelha requests.Session.request, mais a política e a tentativa
        sess: requests.Session,
        method: str,
        url: str,
        policy: RequestPolicy,
        attempt: int,
        kwargs: dict[str, Any],
    ) -> requests.Response | None:
        """Faz uma tentativa; devolve ``None`` quando um erro de rede será retentado.

        Erro de rede retentável gasta tentativa do mesmo ``max_retries`` dos
        status; na última, a exceção original é relançada (o motivo continua
        ``timeout`` ou ``conexao``).
        """
        if policy.timeout is not None and "timeout" not in kwargs:
            kwargs = {**kwargs, "timeout": policy.timeout}
        try:
            return _pedir_de_novo_se_a_conexao_caiu(sess, method, url, kwargs)
        except ERROS_DE_REDE as exc:
            if not policy.retries_network_error(exc) or attempt == policy.max_retries:
                raise
            wait = policy.espera(attempt)
            logger.warning(
                "%s em %s %s (tentativa %d/%d). Aguardando %.2fs.",
                type(exc).__name__, method, url, attempt, policy.max_retries, wait,
            )
            time.sleep(wait)
            return None

    def _configure_session(self, session: requests.Session) -> None:
        """Hook para subclasses montarem adapters customizados (TLS, cookies, etc.); default no-op."""

    def _request_with_retry(  # noqa: PLR0913 - espelha requests.Session.request, mais as opções da política
        self,
        method: str,
        url: str,
        *,
        session: requests.Session | None = None,
        perfil: str | None = None,
        max_retries: int | np.integer | None = None,
        base_backoff: float | None = None,
        expect_json: bool | None = None,
        on_response: Callable[[requests.Response], None] | None = None,
        **kwargs: Any,
    ) -> requests.Response:
        """Executa ``method`` em ``url`` com retry exponencial.

        Args:
            method: Verbo HTTP (``"GET"``, ``"POST"``, ...).
            url: URL alvo.
            session: ``requests.Session`` que sobrepõe ``self.session`` nesta chamada.
            perfil: Nome de um perfil de ``perfis_http``; ``None`` usa
                :data:`DEFAULT_POLICY`. Fornece timeout (se a chamada não traz
                ``timeout=``), tentativas, backoff, status retentáveis e headers.
            max_retries: Tentativas, inclusive a primeira; ``None`` usa a política.
            base_backoff: Base do backoff exponencial; ``None`` usa a política.
            expect_json: Com ``True``, corpo vazio/não-JSON numa resposta < 400
                é retentado com backoff. ``None`` usa a política.
            on_response: Callback chamado em cada resposta crua, antes da
                decisão de retry; se levantar, a exceção propaga sem novas
                tentativas (ex.: o 403 de bot-challenge).
            **kwargs: Encaminhados para ``session.request``.

        Returns:
            A primeira resposta com status < 400 (e corpo JSON, com ``expect_json``).

        Raises:
            TypeError: ``session`` não é ``None`` nem ``requests.Session``.
            ValueError: Política inválida ou ``perfil`` não declarado.
            RetryExhaustedError: Status retentável até esgotar ``max_retries``.
            requests.RequestException: Timeout ou erro de conexão, na primeira
                ocorrência ou na última tentativa se a política o retenta.
            InvalidJSONResponseError: Corpo não-JSON após ``max_retries`` com ``expect_json``.
            requests.HTTPError: 4xx não retentável; no 401 com
                ``credencial_de_quem_usa``, ``CredencialRecusadaError``.
        """
        if session is not None and not isinstance(session, requests.Session):
            raise TypeError(
                f"session deve ser requests.Session, recebido {type(session).__name__}"
            )
        policy = self._resolve_policy(perfil, max_retries, base_backoff, expect_json=expect_json)
        max_retries = policy.max_retries
        kwargs = self._com_headers_do_perfil(perfil, kwargs)

        sess = session if session is not None else self.session

        for attempt in range(1, max_retries + 1):
            resp = self._send_once(sess, method, url, policy, attempt, kwargs)
            if resp is None:
                continue
            if on_response is not None:
                on_response(resp)
            decidida = self._decidir_resposta(resp, method, url, policy, attempt)
            if decidida is not None:
                return decidida

        # Inalcançável: o loop sai sempre via return, RetryExhaustedError ou raise_for_status.
        raise RuntimeError("loop de retry terminou sem decisão")  # pragma: no cover

    def _decidir_resposta(
        self,
        resp: requests.Response,
        method: str,
        url: str,
        policy: RequestPolicy,
        attempt: int,
    ) -> requests.Response | None:
        """Decide, pela resposta, uma tentativa de :meth:`_request_with_retry`.

        Devolve a resposta aceita (status < 400 e, com ``expect_json``, corpo
        JSON). Devolve ``None`` para tentar de novo, depois da espera, no corpo
        não-JSON e no status retentável; na última tentativa, levanta
        ``InvalidJSONResponseError`` ou ``RetryExhaustedError``. O status não
        retentável sai por :meth:`_levantar_status`.
        """
        if resp.status_code < 400:
            if not policy.expect_json or self._response_is_json(resp):
                return resp
            if attempt == policy.max_retries:
                raise InvalidJSONResponseError.da_resposta(resp, url=url, attempts=attempt)
            backoff_wait = policy.espera(attempt)
            logger.warning(
                "Corpo nao-JSON em HTTP %s %s %s (tentativa %d/%d). Aguardando %.2fs.",
                resp.status_code, method, url, attempt, policy.max_retries, backoff_wait,
            )
            time.sleep(backoff_wait)
            return None

        if resp.status_code in policy.retryable_statuses:
            if attempt == policy.max_retries:
                raise RetryExhaustedError(resp.status_code, attempt)
            wait = self._status_wait(resp, attempt, policy)
            logger.warning(
                "HTTP %s em %s %s (tentativa %d/%d). Aguardando %.2fs.",
                resp.status_code, method, url, attempt, policy.max_retries, wait,
            )
            time.sleep(wait)
            return None

        self._levantar_status(resp)
        return None

    def _com_headers_do_perfil(self, perfil: str | None, kwargs: dict[str, Any]) -> dict[str, Any]:
        """Os ``kwargs`` com os headers do perfil por baixo dos da chamada (``None`` na chamada tira o header)."""
        do_perfil = self.headers_por_perfil.get(perfil) if perfil is not None else None
        if not do_perfil:
            return kwargs
        headers: CaseInsensitiveDict[str | None] = CaseInsensitiveDict(do_perfil)
        headers.update(kwargs.get("headers") or {})
        return {**kwargs, "headers": headers}

    def _levantar_status(self, resp: requests.Response) -> None:
        """O ``raise_for_status`` da resposta; o 401 da credencial de quem usa sai ``CredencialRecusadaError``."""
        try:
            resp.raise_for_status()
        except requests.HTTPError as exc:
            if self.credencial_de_quem_usa and resp.status_code == STATUS_TOKEN_INVALIDO:
                raise CredencialRecusadaError(*exc.args, request=exc.request, response=resp) from None
            raise

    @staticmethod
    def _response_is_json(resp: requests.Response) -> bool:
        """Retorna ``True`` se o corpo da resposta for JSON válido."""
        try:
            resp.json()
        except ValueError:  # json.JSONDecodeError é subclasse de ValueError
            return False
        return True

    @classmethod
    def _status_wait(cls, resp: requests.Response, attempt: int, policy: RequestPolicy) -> float:
        """Espera antes de retentar: ``Retry-After`` entre 0 e ``max_retry_after``, ou :meth:`RequestPolicy.espera`."""
        wait = cls._parse_retry_after(resp.headers.get("Retry-After"))
        if wait is None:
            return policy.espera(attempt)
        return min(max(0.0, wait), float(policy.max_retry_after))

    @staticmethod
    def _parse_retry_after(header: str | None) -> float | None:
        """Parseia ``Retry-After`` só como segundos finitos (sem HTTP-date); inválido ou ausente dá ``None``."""
        if header is None:
            return None
        try:
            segundos = float(header)
        except (TypeError, ValueError):
            return None
        return segundos if math.isfinite(segundos) else None
