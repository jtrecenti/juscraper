"""HTTPScraper — base com session compartilhada e retry exponencial.

Camada entre :class:`BaseScraper` e os scrapers concretos. Centraliza:

* ``_request_with_retry``, com backoff exponencial e ``Retry-After`` numérico,
  na sessão de :func:`~juscraper.core.sessao.nova_sessao`.
* :class:`RequestPolicy`, em perfis nomeados que cada scraper declara em
  ``perfis_http`` e o usuário ajusta com ``politica=``.

Uso interno; não exportado em ``juscraper.__init__``.
"""
from __future__ import annotations

import logging
import math
import numbers
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, replace
from importlib.metadata import version
from typing import Any, ClassVar, Protocol, TypeAlias

import requests
from requests.structures import CaseInsensitiveDict
from urllib3.exceptions import ProtocolError

from juscraper.common.sob_demanda import np
from juscraper.core.base import BaseScraper, recusar_argumentos_desconhecidos
from juscraper.core.exceptions import CredencialRecusadaError, InvalidJSONResponseError, RetryExhaustedError
from juscraper.core.failures import STATUS_TOKEN_INVALIDO
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.sessao import (
    CompressaoNaoSuportadaError,
    nova_sessao,
    numero_positivo,
    timeout_em_tupla,
    timeout_valido,
)

__all__ = [
    "DEFAULT_POLICY",
    "ERROS_DE_REDE",
    "RETRYABLE_STATUSES",
    "STATUS_PASSAGEIROS",
    "USER_AGENT_DO_JUSCRAPER",
    # Importável daqui porque o CHANGELOG da 0.7.0 publicou ``juscraper.core.http.CompressaoNaoSuportadaError``
    # para o ``except`` de quem usa; a classe é de :mod:`juscraper.core.sessao`, que a levanta.
    "CompressaoNaoSuportadaError",
    "HTTPScraper",
    "RaspadorHTTP",
    "RequestFn",
    "RequestPolicy",
    "conexao_fechada_pelo_servidor",
    "requisitar_pelo_raspador",
]

logger = logging.getLogger("juscraper.core.http")

RETRYABLE_STATUSES: frozenset[int] = frozenset({403, 429, 500, 502, 503, 504})
"""Status codes que disparam retry com backoff exponencial.

O ``403`` entra porque WAFs (como o do eSAJ) o devolvem de forma intermitente;
o 403 permanente acaba em ``RetryExhaustedError``. O raspador em que 403 nega o
recurso (ex.: PDPJ) declara perfis com :data:`STATUS_PASSAGEIROS`."""

STATUS_PASSAGEIROS: frozenset[int] = RETRYABLE_STATUSES - {403}
"""Os de :data:`RETRYABLE_STATUSES` sem o ``403``, para o perfil em que o 403 não passa ao repetir.

No PDPJ e no JusBR, com token válido, o 403 nega um recurso (uma peça
sigilosa, por exemplo); na busca do TSE, o caminho de um TRE o devolve sempre."""


USER_AGENT_DO_JUSCRAPER = f"juscraper/{version('juscraper')} (https://github.com/jtrecenti/juscraper)"
"""O ``User-Agent`` da sessão de todo raspador (:class:`HTTPScraper`); o de navegador é o de :mod:`.waf`."""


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


def _esperar_a_nova_tentativa(falha: str, attempt: int, policy: RequestPolicy, wait: float) -> None:
    """Registra a ``falha`` da ``attempt`` (o que houve e em que pedido) e espera ``wait`` segundos."""
    logger.warning("%s (tentativa %d/%d). Aguardando %.2fs.", falha, attempt, policy.max_retries, wait)
    time.sleep(wait)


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
    repetir um POST que guarda estado na sessão pode duplicar o efeito. Só o
    ``max_retries`` tem kwarg por chamada, que vence o da política.

    Attributes:
        timeout: Repassado a ``session.request`` quando a chamada não traz
            ``timeout=`` (default 60 s). Segundos ou o par ``(conexão,
            leitura)``, por leitura do socket; o pedido inteiro tem o prazo de
            :func:`~juscraper.core.sessao.prazo_total`. ``None`` deixa o pedido sem prazo.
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
        sleep_time: float = 1.0,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
        **kwargs: Any,
    ) -> None:
        """Cria a sessão HTTP e resolve os perfis de requisição.

        Args:
            tribunal_name: Sigla do tribunal; vazio usa o nome da classe.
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

    def _resolve_policy(self, perfil: str | None, max_retries: int | np.integer | None) -> RequestPolicy:
        """Política efetiva da chamada: perfil (ou default), com o ``max_retries`` da chamada por cima."""
        if perfil is None:
            policy = DEFAULT_POLICY
        elif perfil in self._perfis_http:
            policy = self._perfis_http[perfil]
        else:
            raise ValueError(
                f"Perfil HTTP desconhecido em {type(self).__name__}: {perfil!r}. "
                f"Perfis declarados: {sorted(self._perfis_http)}."
            )
        return policy if max_retries is None else replace(policy, max_retries=max_retries)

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
            falha = f"{type(exc).__name__} em {method} {url}"
            _esperar_a_nova_tentativa(falha, attempt, policy, policy.espera(attempt))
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
        on_response: Callable[[requests.Response], None] | None = None,
        kwargs_da_tentativa: Callable[[int], Mapping[str, Any]] | None = None,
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
            on_response: Callback chamado em cada resposta crua, antes da
                decisão de retry; se levantar, a exceção propaga sem novas
                tentativas (ex.: o 403 de bot-challenge).
            kwargs_da_tentativa: Recebe o número da tentativa (1-based), depois
                da espera dela, e devolve kwargs que vencem os da chamada só
                nela: o pedido que não pode ir repetido igual (o token de uso
                único do TSE) monta o seu a cada tentativa.
            **kwargs: Encaminhados para ``session.request``.

        Returns:
            A primeira resposta com status < 400 (e corpo JSON, com ``expect_json`` na política).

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
        policy = self._resolve_policy(perfil, max_retries)
        kwargs = self._com_headers_do_perfil(perfil, kwargs)
        sess = session if session is not None else self.session
        for attempt in range(1, policy.max_retries + 1):
            da_tentativa = kwargs if kwargs_da_tentativa is None else {**kwargs, **kwargs_da_tentativa(attempt)}
            resp = self._send_once(sess, method, url, policy, attempt, da_tentativa)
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
            falha = f"Corpo nao-JSON em HTTP {resp.status_code} {method} {url}"
            _esperar_a_nova_tentativa(falha, attempt, policy, policy.espera(attempt))
            return None

        if resp.status_code in policy.retryable_statuses:
            if attempt == policy.max_retries:
                raise RetryExhaustedError(resp.status_code, attempt)
            wait = self._status_wait(resp, attempt, policy)
            _esperar_a_nova_tentativa(f"HTTP {resp.status_code} em {method} {url}", attempt, policy, wait)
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
