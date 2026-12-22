"""HTTPScraper — base com session compartilhada e retry exponencial.

Camada inserida entre :class:`BaseScraper` e os scrapers concretos. Centraliza:

* Criação de ``requests.Session`` com User-Agent padrão, por :func:`nova_sessao`,
  que recusa a resposta comprimida que o urllib3 não descomprime.
* Hook ``_configure_session(session)`` (mesmo nome/contrato de
  ``courts/_esaj/base.py``).
* ``_request_with_retry`` com backoff exponencial ``base_backoff ** attempt``
  para 429/5xx e respeito a ``Retry-After`` numérico.
* Validação ``isinstance(session, requests.Session)`` no override por chamada
  (resolve #185 — ``session`` fica fora do schema pydantic por design).
* :class:`RequestPolicy` — timeout, tentativas, backoff, status retentáveis e
  retry opcional em timeout/erro de conexão, agrupados em perfis nomeados que
  cada scraper declara em ``perfis_http`` e o usuário ajusta com ``politica=``.
* :class:`SessaoComPrazo` — a sessão de todo pedido do pacote, que dá ao
  pedido inteiro um prazo de relógio (:func:`prazo_total`) além do ``timeout``
  por leitura do ``requests``.

Não exportado em ``juscraper.__init__`` — uso interno (ainda em rollout pelas
Fases 1-4 do refactor #194).
"""
from __future__ import annotations

import logging
import math
import numbers
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, replace
from typing import Any, ClassVar, TypeAlias, TypeVar

import numpy as np
import requests
from requests.adapters import BaseAdapter
from requests.structures import CaseInsensitiveDict
from urllib3.exceptions import ProtocolError
from urllib3.response import HTTPResponse

from juscraper import __version__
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

``403`` foi incluído por causa do TJSP eSAJ (#233): o WAF do eSAJ retorna 403
intermitente em raspagens longas, mesmo sem o cliente bater em rate limit
clássico (que daria 429). Como o 403 é produzido pelo WAF e não por
autenticação/autorização do recurso, retentar com backoff resolve a maioria
dos casos transitórios. 403 ``permanente`` (ex.: credenciais inválidas) ainda
acaba caindo em ``RetryExhaustedError`` após ``max_retries`` tentativas, o que
é o sintoma certo — o WAF não distingue os dois casos pelo status code.

A decisão aplica-se globalmente: todos os scrapers que delegam ao
``_request_with_retry`` herdam o comportamento. Consumidores que distinguem
403-de-auth de 403-de-WAF (ex.: PDPJ, onde 403 nega o recurso) declaram
perfis de :class:`RequestPolicy` com ``retryable_statuses`` sem o 403, como
``PdpjScraper.perfis_http``."""


def numero_positivo(valor: object) -> bool:
    """Diz se ``valor`` é número real positivo e finito; ``bool`` fica de fora.

    ``numbers.Real`` aceita também os escalares do numpy, comuns em política
    lida de uma planilha ou de um DataFrame.
    """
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

USER_AGENT_DO_JUSCRAPER = f"juscraper/{__version__} (https://github.com/jtrecenti/juscraper)"
"""O ``User-Agent`` da sessão de todo raspador (:class:`HTTPScraper`); o de navegador é o de :mod:`.waf`."""


def timeout_em_tupla(valor: _T | list[float]) -> _T | tuple[float, float]:
    """``valor`` com o par ``(conexão, leitura)`` em tupla, a forma que o ``requests`` aceita.

    A lista chega de ``politica=`` ou de opção lida de JSON, já conferida por
    :func:`timeout_valido`; o que não é lista volta como veio.
    """
    return (valor[0], valor[1]) if isinstance(valor, list) else valor


LEITURAS_NO_PRAZO_TOTAL = 4
"""Quantos prazos de leitura do ``timeout`` cabem no prazo total do pedido, depois do de conexão."""


def prazo_total(timeout: object) -> float | None:
    """O prazo de relógio do pedido inteiro com ``timeout``: a conexão mais quatro leituras.

    O ``timeout`` do ``requests`` limita cada leitura do socket, e não o
    pedido: o servidor que manda a resposta a conta-gotas, abaixo dele, prende
    o pedido o quanto quiser (o ``cjsg`` do TJRO, com ``timeout=30``, ficou
    5 min 48 s preso em 18/12/2026). O número vale para a conexão e para a
    leitura, como no ``requests``: ``timeout=30`` dá 150 s, e ``(10, 120)``
    dá 490 s. ``None`` (sozinho ou num lado do par) e o que não é número nem
    par não têm prazo total.
    """
    if not timeout_valido(timeout, aceita_none=False):
        return None
    conexao, leitura = timeout if isinstance(timeout, (tuple, list)) else (timeout, timeout)
    return float(conexao) + LEITURAS_NO_PRAZO_TOTAL * float(leitura)


VAZAO_MINIMA_DO_CORPO = 32 * 1024
"""Bytes por segundo do corpo que mantêm o pedido vivo além do prazo total.

Cada pedaço do corpo que chega estende o prazo em ``len(pedaço) /
VAZAO_MINIMA_DO_CORPO`` segundos: o PDF grande que chega a 200 KB/s nunca
o alcança, e o conta-gotas, sim.
"""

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

    É a sessão de todo pedido do pacote, criada por :func:`nova_sessao`. O prazo vale para
    o pedido inteiro, da conexão ao fim do corpo, com os redirecionamentos, e
    para qualquer adapter montado; o corpo que chega a
    :data:`VAZAO_MINIMA_DO_CORPO` ou mais o estende, e o download grande não
    o estoura. Esgotado, o pedido levanta
    :class:`~juscraper.core.exceptions.PrazoTotalEsgotadoError`, um
    ``requests.Timeout``. Sem ``timeout``, o pedido segue sem prazo, como no
    ``requests``.

    O adapter roda numa thread (:func:`rodar_em_thread_interrompivel`), porque
    o ``requests`` não tem como interromper a leitura em curso; quem chama
    espera até o prazo. O pedido que estoura fica para trás até o servidor
    terminar ou o ``timeout`` de uma leitura vencer, e a resposta que ainda
    chegar é fechada sem tocar na sessão (cookies, redirecionamento), que
    fica com quem chama. O adapter que já limita o pedido inteiro, como o
    ``TLSNavegadorAdapter`` (o ``curl_cffi`` soma conexão e leitura num prazo
    só, menor que este), declara ``limita_o_pedido_inteiro`` e pede na thread
    de quem chama. Regras e limites: ``docs/_dev/falhas.md`` > **Prazo total
    do pedido**.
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
        """O adapter de ``url``; durante um pedido com prazo, embrulhado em :class:`_AdapterNoPrazo`.

        Fora de :meth:`send` (``session.get_adapter(url)`` lido por quem monta
        a sessão ou pelo teste), o adapter montado volta como está.
        """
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
        """O ``send`` do adapter com o corpo lido, ou :class:`PrazoTotalEsgotadoError` no fim do prazo.

        O ``Session.send`` passa ``stream``, ``timeout``, ``verify``, ``cert`` e
        ``proxies`` por nome, e eles seguem assim ao adapter embrulhado.
        """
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

        O ``Session.send`` lê ``.content`` depois e o encontra pronto. O
        ``_content`` é o corpo guardado do ``requests``, ``False`` até ser lido
        (os tipos dizem ``bytes | None``); a resposta montada à mão com ele já
        preenchido fica como está. O pedido abandonado para no pedaço seguinte.
        """
        # pylint: disable=protected-access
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

    É a corrida do keep-alive: o servidor fecha a conexão ociosa no instante em
    que o pedido sai por ela, reaproveitada do pool. O urllib3 a entrega como
    ``ProtocolError("Connection aborted.", RemoteDisconnected(...))`` (ou com
    ``ConnectionResetError``/``BrokenPipeError``), e o ``requests``, como
    ``requests.ConnectionError``. O ``TLSNavegadorAdapter`` (``curl_cffi``)
    põe a mesma causa, sem o ``ProtocolError``, em ``args[0]``. Host fora do
    ar, conexão recusada e prazo de conexão chegam como ``MaxRetryError`` e
    ficam de fora, assim como a queda
    no meio do corpo (``ChunkedEncodingError``). A exceção não diz se a
    conexão veio do pool: o reset numa conexão nova também conta, e ganha a
    mesma repetição única.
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

    O urllib3 descarta a conexão que caiu, e a repetição sai por um socket
    novo. POST fica de fora (#440). Não gasta tentativa da política: a segunda
    queda seguida sobe ao ``_send_once``, que a submete a ``retry_on_connection_error``.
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
"""O pacote que faz o urllib3 descomprimir cada codificação, pelo extra do próprio urllib3, que escolhe o da versão.

O ``-U`` do ``zstd``: o urllib3 1.x não tem o extra nem descomprime ``zstd``.
"""

_COMPRESSOES: frozenset[str] = frozenset({
    "aes128gcm", "br", "compress", "dcb", "dcz", "deflate", "exi", "gzip", "pack200-gzip", "x-compress", "x-gzip",
    "zstd",
})
"""As codificações do registro de *content codings* da IANA, menos ``identity``: as que comprimem (ou cifram) o corpo.

O valor fora delas (``UTF-8``, ``none``, ``binary``) é cabeçalho mal
configurado do servidor, com o corpo sem compressão, que o urllib3 entrega
como veio: recusá-lo trocaria a página legível por um erro.
"""


class CompressaoNaoSuportadaError(_RecriaSemInit, ErroComMotivo):
    """A resposta veio comprimida numa codificação que o urllib3 instalado não descomprime.

    O urllib3 entrega cru, sem aviso, o corpo cujo ``Content-Encoding`` ele
    não conhece (``br`` sem o brotli, ``zstd`` sem o suporte a ele): o parser
    leria o corpo comprimido como texto e levantaria
    :class:`~juscraper.core.exceptions.PaginaInesperadaError`, ou devolveria
    vazio, sem dizer a causa. Levantada por :func:`conferir_compressao`, o
    gancho de resposta de toda sessão do pacote (:func:`nova_sessao`), antes
    de o corpo ser lido. Vira a linha
    :data:`~juscraper.core.failures.MOTIVO_COMPRESSAO_NAO_SUPORTADA`. Não é
    ``requests.RequestException``: repetir o pedido na hora traria a mesma
    codificação, e os laços que repetem a falha de transporte não a repetem.

    Attributes:
        url: Endereço da resposta.
        content_encoding: O cabeçalho ``Content-Encoding`` como veio.
        nao_suportadas: As codificações do cabeçalho que o urllib3 instalado
            não descomprime, em minúsculas.
    """

    motivo = MOTIVO_COMPRESSAO_NAO_SUPORTADA

    def __init__(self, url: str, content_encoding: str, nao_suportadas: tuple[str, ...]) -> None:
        """Guarda a resposta recusada e diz, na mensagem, o que instalar.

        Args:
            url: Endereço da resposta.
            content_encoding: O cabeçalho ``Content-Encoding`` como veio.
            nao_suportadas: As codificações que o urllib3 não descomprime.
        """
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

    Compara cada compressão do ``Content-Encoding`` (``"gzip, br"`` traz
    duas; ver :data:`_COMPRESSOES`) com
    ``urllib3.response.HTTPResponse.CONTENT_DECODERS``, que só lista ``br`` e
    ``zstd`` com a biblioteca que os descomprime instalada. Só confere a
    resposta 2xx com corpo, a que o raspador lê: a de ``HEAD``, a 204, o
    redirecionamento e o 304 não têm corpo, e o status de erro (4xx, 5xx)
    fica com quem trata o status (a repetição do 429 e do 5xx, o 401 da
    credencial, o 404 do processo não encontrado). O pedido pelo
    ``curl_cffi`` (``core/tls_navegador.py``) chega já descomprimido e sem
    ``Content-Encoding``.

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
    não passam por ``HTTPScraper._request_with_retry``. Confere:
    ``test_sessao_so_por_nova_sessao`` (``tests/test_headers_da_sessao.py``).
    """
    sessao = SessaoComPrazo()
    sessao.hooks["response"].append(conferir_compressao)
    return sessao


def requisitar_pelo_raspador(scraper: HTTPScraper) -> Callable[..., requests.Response]:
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

    Os defaults: ``timeout`` de 60 s, 3 tentativas, backoff ``2.0 ** tentativa``,
    :data:`RETRYABLE_STATUSES` e nenhuma nova tentativa em timeout ou erro de
    conexão. O teto
    ``max_backoff`` só age com mais tentativas ou base maior que os defaults.

    ``retry_on_timeout`` e ``retry_on_connection_error`` ficam desligados no
    padrão e se ligam por perfil (``perfis_http``) no raspador cujo portal
    derruba conexões: o pedido que estourou o prazo pode ter chegado ao
    servidor, e repetir às cegas um POST de captcha ou de formulário que
    guarda estado na sessão pode duplicar o efeito (decisão sobre #440).

    Os nomes dos campos são os mesmos dos kwargs aceitos por chamada
    (``timeout=``, ``max_retries=``, ``base_backoff=``, ``expect_json=``), e
    o kwarg explícito vence o campo da política.

    Attributes:
        timeout: Repassado a ``session.request`` quando a chamada não traz
            ``timeout=`` (default 60 s). Número positivo e finito de segundos
            ou o par ``(conexão, leitura)``; ver :func:`timeout_valido`. Como
            no ``requests``, vale por leitura do socket; o pedido inteiro tem
            o prazo de :func:`prazo_total` (conexão mais quatro leituras), que
            :class:`SessaoComPrazo` aplica. ``None`` não injeta nada, e o
            pedido fica sem prazo nenhum.
        max_retries: Número máximo de tentativas, inclusive a primeira.
        base_backoff: Base do backoff exponencial entre tentativas.
        max_backoff: Teto, em segundos, da espera do backoff exponencial
            (default 300). Sem ele, ``base_backoff`` alto ou muitas tentativas
            esperariam horas, ou estourariam o ``float`` no primeiro recuo. Não
            limita o ``Retry-After`` que o servidor manda; ver ``max_retry_after``.
        max_retry_after: Teto, em segundos, da espera pedida pelo
            ``Retry-After`` numérico do servidor (default 300). Acima dele, a
            nova tentativa sai depois do teto: um ``Retry-After: 86400``
            prenderia a coleta por um dia.
        retryable_statuses: Status HTTP que disparam nova tentativa.
        retry_on_timeout: Retenta ``requests.Timeout`` de leitura.
        retry_on_connection_error: Retenta ``requests.ConnectionError`` e
            ``requests.exceptions.ChunkedEncodingError`` (conexão que cai no
            meio do corpo). Inclui ``requests.ConnectTimeout``, que herda das
            duas classes e é tratado como falha de conexão: estourar o prazo de
            conexão indica host inalcançável, não resposta lenta.
        expect_json: Exige corpo JSON nas respostas com status < 400; ver o
            argumento de mesmo nome de ``HTTPScraper._request_with_retry``.
            Declarado no perfil cujas respostas são todas JSON, em vez de
            repetido em cada chamada.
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
        """Valida os campos numéricos e congela ``retryable_statuses`` e ``timeout``.

        A validação vale para os perfis, para o ajuste por ``politica=`` e para
        os kwargs ``max_retries=`` e ``base_backoff=`` por chamada, que passam
        por ``replace``: sem ela, ``max_retries=2.5``, ``base_backoff="2"`` ou
        ``timeout=-1`` só estourariam na primeira requisição ou no primeiro
        status retentável, no meio da coleta. O ``timeout=`` por chamada vai
        direto ao ``requests``.
        """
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
        """Segundos de backoff depois da ``tentativa``: ``base_backoff ** tentativa``, até ``max_backoff``.

        A potência de ``float`` levanta ``OverflowError`` com base enorme
        (``1e200 ** 2``); o ``except`` a trata como ``inf``, que cai no teto.
        """
        try:
            exponencial = float(self.base_backoff) ** tentativa
        except OverflowError:
            exponencial = math.inf
        return min(exponencial, float(self.max_backoff))

    def retries_network_error(self, exc: requests.RequestException) -> bool:
        """Diz se ``exc`` (timeout ou erro de conexão) merece nova tentativa.

        A conexão é testada antes de ``Timeout`` porque ``ConnectTimeout``
        herda dos dois e deve seguir a opção de conexão, na mesma ordem de
        ``juscraper.core.failures.motivo_falha``.
        """
        if isinstance(exc, _ERROS_DE_CONEXAO):
            return self.retry_on_connection_error
        return self.retry_on_timeout


DEFAULT_POLICY = RequestPolicy()
"""Política das chamadas sem ``perfil=``: os defaults de :class:`RequestPolicy`, com ``timeout`` de 60 s."""

_POLICY_FIELDS: frozenset[str] = frozenset(f.name for f in fields(RequestPolicy))

RequestFn: TypeAlias = Callable[..., requests.Response]
"""Tipo do callable bound do ``HTTPScraper._request_with_retry``.

Repassado a ``courts/<xx>/download.py::cjsg_download_manager`` (Fase 1 do
refactor #194) para centralizar retry + ``raise_for_status`` sem expor a
``session`` do client. Contrato esperado em runtime:

* ``method`` (1o positional) — verbo HTTP (``"GET"``, ``"POST"``, ...).
* ``url`` (2o positional) — URL alvo.
* kwargs livres — encaminhados a ``requests.Session.request`` (``json=``,
  ``data=``, ``headers=``, ``timeout=``, ...). ``max_retries``,
  ``base_backoff`` e ``expect_json`` tambem sao aceitos para sobrepor o default.
* ``perfil=`` — nome de um perfil de :class:`RequestPolicy` declarado pelo
  scraper em ``perfis_http``. Consumido antes de ``session.request``.

A response retornada e garantida com ``status_code < 400`` (4xx ja foi
via ``raise_for_status``; 5xx/429 ja esgotou ``max_retries`` ->
``RetryExhaustedError``). O caller le o corpo JSON com ``exigir_json`` ou
``corpo_json`` (``juscraper.core.parse_utils``), ou le ``.text``, sem se
preocupar com retry de transitorios.

Com ``expect_json=True``, na chamada ou no perfil, a response retornada tem ainda corpo JSON valido
garantido: 200 com corpo vazio/nao-JSON e tratado como transitorio (retry com
backoff) e, persistindo, levanta ``InvalidJSONResponseError`` em vez do
``json.JSONDecodeError`` opaco. Ver #275.

Implementado como ``Callable[..., Response]`` (e nao ``Protocol``) por
compatibilidade com mypy: o ``__call__`` do bound method tem keyword
args nomeados (``session``/``max_retries``/``base_backoff``) que nao
casam estritamente com ``**kwargs: Any`` em ``Protocol`` matching."""


class HTTPScraper(BaseScraper):
    """Base para scrapers que fazem requisições HTTP.

    Subclasses declaram perfis de requisição em ``perfis_http`` (por exemplo,
    ``{"listagem": RequestPolicy(...), "documento": RequestPolicy(...)}``) e
    escolhem o perfil por chamada com ``_request_with_retry(..., perfil=...)``.
    O usuário ajusta campos de um perfil no construtor com ``politica=``.

    Os headers que todo pedido de um perfil leva vão em ``headers_por_perfil``,
    e o ``headers=`` da chamada vence o do perfil (``docs/_dev/falhas.md`` >
    **Política HTTP por perfil**).

    O raspador que pede com a credencial de quem usa (a chave do DataJud, o
    token da PDPJ e do JusBR) liga ``credencial_de_quem_usa``: o HTTP 401
    dele sai :class:`~juscraper.core.exceptions.CredencialRecusadaError`, que
    propaga em todo laço. Nos demais, o 401 é da sessão do portal e sai
    ``requests.HTTPError``, falha do item como os outros status.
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

        Um por instância, criado no construtor: a subclasse e os módulos de
        download da família o usam em ``with ....pedido(self.sleep_time):``,
        sem criar o seu. As threads que compartilham a instância compartilham
        a espera e a trava. Quem usa outro intervalo, e por quê, está em
        ``docs/_dev/falhas.md`` > **Pausa entre pedidos**.
        """
        return self._intervalo

    @classmethod
    def _merge_politica(
        cls, politica: Mapping[str, Mapping[str, Any]] | None
    ) -> dict[str, RequestPolicy]:
        """Aplica os ajustes de ``politica=`` sobre os perfis declarados.

        A mescla é por campo: um perfil ajustado mantém tudo o que o scraper
        declarou e não foi passado. Substituir o perfil inteiro devolveria, em
        silêncio, os defaults do core (403 retentável, sem retry em timeout)
        ao scraper que os tinha mudado.

        Raises:
            ValueError: Se o scraper não declara perfis, se um perfil ou campo
                é desconhecido. Sem perfis declarados, o scraper ainda passa
                ``timeout=`` literal na chamada, que venceria o ajuste; o erro
                evita que ``politica=`` seja ignorada sem aviso.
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

        O ``timeout`` da política entra só quando a chamada não traz
        ``timeout=``: o argumento explícito vence.

        Timeout e erro de conexão retentáveis gastam uma tentativa do mesmo
        ``max_retries`` dos status. Na última tentativa a exceção original é
        relançada, e não trocada por ``RetryExhaustedError``: o motivo de falha
        continua sendo ``timeout`` ou ``conexao``, que não têm status HTTP.

        Antes da política, o GET ou HEAD que cai com a conexão fechada pelo
        servidor (ver :func:`conexao_fechada_pelo_servidor`) é repetido uma
        vez, na hora, em todo perfil, sem gastar tentativa.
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
        """Hook para subclasses montarem adapters customizados (TLS, cookies, etc.).

        Default: no-op. Mesma assinatura/semântica de ``EsajSearchScraper._configure_session``
        em ``courts/_esaj/base.py`` — quando a Fase 2 (#203) trocar a herança,
        o override existente do TJCE continua funcionando sem mudança.
        """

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
            session: ``requests.Session`` para sobrepor ``self.session`` nesta
                chamada. Default ``None``.
            perfil: Nome de um perfil declarado em ``perfis_http``. ``None``
                usa :data:`DEFAULT_POLICY`. O perfil fornece ``timeout`` (só
                quando a chamada não traz ``timeout=``), tentativas, backoff,
                status retentáveis e retry em timeout/erro de conexão; os
                headers, ``headers_por_perfil``.
            max_retries: Número máximo de tentativas (inclusive a primeira).
                ``None`` usa o valor da política; valor explícito vence.
            base_backoff: Base do backoff exponencial (``base_backoff ** attempt``
                segundos entre tentativas, até o ``max_backoff`` da política).
                ``None`` usa o valor da política.
            expect_json: Se ``True``, valida que o corpo de uma resposta com
                status < 400 é JSON. Corpo vazio/não-JSON é tratado como
                transitório (retry com backoff); persistindo, levanta
                ``InvalidJSONResponseError``. ``None`` usa o valor da política,
                ``False`` no default: o caller lê o corpo com ``exigir_json``,
                e um corpo inválido levanta ``InvalidJSONResponseError`` na
                primeira ocorrência, sem nova tentativa (#275).
            on_response: Callback opcional invocado em cada resposta crua, antes
                de qualquer decisão de retry/``raise_for_status``. Use para
                inspeção que precisa curto-circuitar o retry — se o callback
                levantar, a exceção propaga imediatamente, sem novas tentativas.
                Caso de uso: detectar o 403 de bot-challenge (Akamai) e levantar
                ``BotChallengeBlockedError`` em vez de retentar um bloqueio
                session-wide (403 está em ``RETRYABLE_STATUSES``). Default
                ``None`` — sem inspeção, comportamento idêntico ao anterior.
            **kwargs: Encaminhados para ``session.request``.

        Returns:
            ``requests.Response`` na primeira resposta com status < 400 (e, se
                ``expect_json=True``, com corpo JSON válido).

        Raises:
            TypeError: Se ``session`` não for ``None`` nem ``requests.Session``.
            ValueError: Se ``max_retries`` não for inteiro >= 1, se
                ``base_backoff`` não for número positivo e finito ou se
                ``perfil`` não estiver declarado.
            RetryExhaustedError: Quando esgota ``max_retries`` em status retryable.
            requests.Timeout: Na primeira ocorrência, ou na última tentativa se a política o retenta.
            requests.ConnectionError: Na primeira ocorrência, ou na última tentativa se a política o retenta.
            requests.exceptions.ChunkedEncodingError: Na primeira ocorrência, ou na última tentativa
                se a política o retenta.
            InvalidJSONResponseError: Quando ``expect_json`` vale (na chamada ou no perfil) e o corpo permanece
                vazio/não-JSON após ``max_retries``.
            requests.HTTPError: Para 4xx não-retryable (via ``raise_for_status``); no 401 do raspador
                com ``credencial_de_quem_usa``, a subclasse ``CredencialRecusadaError``.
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
            if resp.status_code < 400:
                if policy.expect_json and not self._response_is_json(resp):
                    if attempt == max_retries:
                        raise InvalidJSONResponseError.da_resposta(resp, url=url, attempts=attempt)
                    backoff_wait = policy.espera(attempt)
                    logger.warning(
                        "Corpo nao-JSON em HTTP %s %s %s (tentativa %d/%d). Aguardando %.2fs.",
                        resp.status_code, method, url, attempt, max_retries, backoff_wait,
                    )
                    time.sleep(backoff_wait)
                    continue
                return resp

            if resp.status_code in policy.retryable_statuses:
                if attempt == max_retries:
                    raise RetryExhaustedError(resp.status_code, attempt)
                wait = self._status_wait(resp, attempt, policy)
                logger.warning(
                    "HTTP %s em %s %s (tentativa %d/%d). Aguardando %.2fs.",
                    resp.status_code, method, url, attempt, max_retries, wait,
                )
                time.sleep(wait)
                continue

            self._levantar_status(resp)

        # Inalcançável: o loop sai sempre via return, RetryExhaustedError ou raise_for_status.
        raise RuntimeError("loop de retry terminou sem decisão")  # pragma: no cover

    def _com_headers_do_perfil(self, perfil: str | None, kwargs: dict[str, Any]) -> dict[str, Any]:
        """Os ``kwargs`` do pedido com os headers do perfil por baixo dos da chamada, sem distinguir maiúsculas.

        O ``None`` da chamada passa adiante: o ``requests`` tira o header do pedido.
        """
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
        """Retorna ``True`` se o corpo da resposta for JSON válido.

        Usado por ``_request_with_retry(expect_json=True)`` para distinguir um
        200 legítimo de um 200 com corpo vazio/não-JSON (transitório do backend).

        O caller lê o corpo de novo (``exigir_json``) após esta validação; isso é
        intencional e barato: ``resp.content`` fica em cache no objeto
        ``Response``, então não há requisição extra, apenas um reparse do corpo
        já em memória.
        """
        try:
            resp.json()
        except ValueError:  # json.JSONDecodeError é subclasse de ValueError
            return False
        return True

    @classmethod
    def _status_wait(cls, resp: requests.Response, attempt: int, policy: RequestPolicy) -> float:
        """Espera antes de retentar um status: ``Retry-After`` numérico ou :meth:`RequestPolicy.espera`.

        O ``Retry-After`` vai de 0 (o negativo de servidores mal-comportados)
        até ``max_retry_after`` da política.
        """
        wait = cls._parse_retry_after(resp.headers.get("Retry-After"))
        if wait is None:
            return policy.espera(attempt)
        return min(max(0.0, wait), float(policy.max_retry_after))

    @staticmethod
    def _parse_retry_after(header: str | None) -> float | None:
        """Parseia ``Retry-After`` apenas como segundos numéricos.

        Decisão da issue #201: backends brasileiros não usam HTTP-date; suporte
        a esse formato fica fora do escopo. Header inválido/ausente → ``None``
        (caller cai no backoff exponencial), inclusive ``inf`` e ``nan``, que o
        ``float`` aceita e o ``time.sleep`` recusa.
        """
        if header is None:
            return None
        try:
            segundos = float(header)
        except (TypeError, ValueError):
            return None
        return segundos if math.isfinite(segundos) else None
