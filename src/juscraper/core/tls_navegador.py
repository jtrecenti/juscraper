"""Transporte com TLS de navegador (``curl_cffi``) para portais cujo anti-bot filtra pela impressão digital TLS.

Alguns portais só respondem a clientes com a impressão digital TLS/HTTP2 de um
navegador. O Akamai na frente da consulta pública do PJe do TRF3
(``pje1g-consultapublica`` e ``pje2g-consultapublica``) deixa a requisição do
``requests`` sem resposta até o timeout, inclusive de IP residencial
(diagnóstico no PR #398). O Cloudflare na frente da consulta pública de 2º
grau do TRF1 (``pje2g-consultapublica.trf1.jus.br``) responde 403 com o
desafio ``cf-mitigated: challenge`` ao ``requests`` e 200 à mesma requisição
com a impressão digital do Chrome (medido em 02/12/2026).
:class:`TLSNavegadorAdapter` é um adapter do ``requests`` que entrega a
requisição ao ``curl_cffi`` imitando o Chrome. A sessão do raspador continua
sendo uma ``requests.Session``, e o retry e os motivos de falha de
:class:`~juscraper.core.http.HTTPScraper` não mudam.

O ``curl_cffi`` é o extra opcional ``juscraper[tls]``. Ele só é importado na
primeira requisição: sem o extra, o raspador é criado, e a primeira
requisição que passa pelo adapter levanta ``ExtraAusenteError`` com a
instrução de instalação. O ``cjsg`` do TRF3 usa o adapter quando o extra está instalado
(:func:`tls_navegador_disponivel`) e, sem ele, segue com o ``requests``, que o
Akamai do portal de jurisprudência deixou sem resposta de IP de datacenter
(15/11/2026) e também de IP residencial (09/12/2026); o timeout da
abertura da busca sem o extra leva uma nota com a instalação.
"""
from __future__ import annotations

import importlib
import io
from http.client import RemoteDisconnected
from types import ModuleType
from typing import TYPE_CHECKING, ClassVar, cast

import requests
from requests.adapters import HTTPAdapter
from requests.utils import select_proxy
from urllib3 import HTTPHeaderDict, HTTPResponse

from .avisos import avisar
from .exceptions import ExtraAusenteError, falta_o_pacote, importando_extra

if TYPE_CHECKING:
    from curl_cffi import CurlOpt
    from curl_cffi.requests import HttpMethod, ProxySpec
    from curl_cffi.requests import Response as CurlResponse
    from curl_cffi.requests import Session as CurlSession

#: Navegador cuja impressão digital TLS/HTTP2 o ``curl_cffi`` reproduz.
IMPERSONATE = "chrome"

# Cabeçalhos que o ``curl_cffi`` controla: repassar os do ``requests`` mudaria a
# impressão digital (``Connection`` não existe em HTTP/2) ou desligaria a
# descompressão automática do corpo.
_CABECALHOS_DO_CURL = frozenset({"connection", "accept-encoding", "content-length", "host"})

# Códigos do curl (``CurlECode``) que a tradução lê sem importar o ``curl_cffi``.
_CURLE_COULDNT_CONNECT = 7
_CURLE_GOT_NOTHING = 52
_CURLE_SEND_ERROR = 55
_CURLE_RECV_ERROR = 56
_CURLE_BAD_CONTENT_ENCODING = 61
_CURLE_HTTP2_STREAM = 92

# Códigos em que a resposta parcial com status quer dizer corpo cortado depois dos cabeçalhos:
# o reset (56) e, em HTTP/2, o ``RST_STREAM`` (92).
_CORTE_DEPOIS_DOS_CABECALHOS = frozenset({_CURLE_RECV_ERROR, _CURLE_HTTP2_STREAM})

# A causa que o urllib3 dá à conexão fechada antes da resposta, por código do curl.
_CAUSA_DA_QUEDA: dict[int, type[OSError]] = {
    _CURLE_GOT_NOTHING: RemoteDisconnected,
    _CURLE_SEND_ERROR: BrokenPipeError,
    _CURLE_RECV_ERROR: ConnectionResetError,
}

# ``CURLOPT_NOPROXY`` (``CurlOpt.NOPROXY``). A libcurl lê ``http_proxy``, ``https_proxy``,
# ``all_proxy`` e ``no_proxy`` do ambiente por conta própria, e o ``trust_env=False`` do
# ``curl_cffi`` 0.7.3 não a impede. ``"*"`` desliga o proxy do ambiente quando o ``requests``
# não escolheu proxy; ``""`` impede o ``no_proxy`` do ambiente de pular o proxy que ele escolheu.
_CURLOPT_NOPROXY = 10177


class TLSNavegadorAdapter(HTTPAdapter):
    """Adapter do ``requests`` que faz a requisição pelo ``curl_cffi`` com TLS do Chrome.

    Os cookies ficam na sessão do ``curl_cffi``, que vive enquanto o adapter
    estiver montado, e não aparecem em ``session.cookies``. Erros de transporte
    do ``curl_cffi`` viram as exceções equivalentes do ``requests``, que a
    política de retry já trata; erros de configuração (URL inválida, navegador
    a imitar desconhecido) sobem como vieram. ``stream`` e ``cert`` são
    ignorados.

    O que o adapter garante, com o teste que confere cada item, e os limites
    conhecidos (timeout da transferência inteira, proxy, HTTP/2, sessão entre
    threads) estão em ``docs/_dev/tls-navegador.md``.
    """

    #: O ``curl_cffi`` já limita a transferência inteira pela soma do ``timeout`` (conexão mais
    #: leitura), menor que o prazo total da ``SessaoComPrazo``: o pedido sai na thread de quem chama,
    #: e a sessão do curl, que não é thread-safe, não é usada por uma thread que ficou para trás.
    limita_o_pedido_inteiro: ClassVar[bool] = True

    def __init__(self, tribunal: str | None = None) -> None:
        """Cria o adapter sem importar o ``curl_cffi``; a sessão nasce na primeira requisição.

        Args:
            tribunal: Sigla que abre a mensagem do ``ExtraAusenteError`` quando
                o extra falta.
        """
        super().__init__()
        self._tribunal = tribunal
        self._sessao_curl: CurlSession | None = None

    def send(self, request: requests.PreparedRequest, *_args: object, **kwargs: object) -> requests.Response:
        """Envia ``request`` pelo ``curl_cffi``.

        ``requests.Session`` chama ``send`` com ``stream``, ``timeout``,
        ``verify``, ``cert`` e ``proxies`` por nome; só ``timeout``, ``verify``
        e ``proxies`` seguem para o ``curl_cffi``. O proxy é o que o
        ``requests`` escolheu: o do ambiente só entra quando a sessão tem
        ``trust_env``, e ele já vem em ``proxies``.

        Raises:
            ExtraAusenteError: Quando o ``curl_cffi`` (extra ``juscraper[tls]``) não está instalado.
            requests.ConnectTimeout: Timeout antes de a conexão se abrir.
            requests.ReadTimeout: Timeout com a conexão aberta.
            requests.exceptions.ProxyError: Falha ao conectar ao proxy, inclusive por timeout.
            requests.exceptions.SSLError: Falha no TLS.
            requests.exceptions.ChunkedEncodingError: Corpo incompleto, inclusive o
                stream HTTP/2 reiniciado depois dos cabeçalhos.
            requests.exceptions.ContentDecodingError: Corpo comprimido que não descomprime.
            requests.ConnectionError: Outro erro de transporte (conexão recusada,
                servidor que fecha sem responder, stream HTTP/2 reiniciado antes
                dos cabeçalhos). A
                conexão que o servidor fecha antes de responder leva a causa
                em ``args[0]``, como no urllib3, e
                :func:`~juscraper.core.http.conexao_fechada_pelo_servidor` a reconhece.
                Os casos e os limites estão em ``docs/_dev/tls-navegador.md``.
        """
        curl = _importar_curl_cffi(self._tribunal)
        if self._sessao_curl is None:
            self._sessao_curl = curl.Session(impersonate=IMPERSONATE)
        url = request.url or ""
        proxy = select_proxy(url, cast("dict[str, str]", kwargs.get("proxies") or {}))
        # Opção da sessão, aplicada a cada pedido: o 0.7.3 não aceita ``curl_options`` por pedido.
        self._sessao_curl.curl_options[cast("CurlOpt", _CURLOPT_NOPROXY)] = "" if proxy else "*"
        try:
            resposta = self._sessao_curl.request(
                cast("HttpMethod", request.method or "GET"),
                url,
                headers={k: v for k, v in request.headers.items() if k.lower() not in _CABECALHOS_DO_CURL},
                data=request.body,
                timeout=kwargs.get("timeout"),
                # O requests pode mandar o caminho de um bundle de CA (str), que o curl_cffi aceita
                # em execução, mas os tipos dele declaram só bool.
                verify=kwargs.get("verify", True),  # type: ignore[arg-type]
                # Só o proxy que o requests escolheu: o curl_cffi tem outra ordem de escolha no dicionário.
                proxies=cast("ProxySpec", {"all": proxy}) if proxy else None,
                allow_redirects=False,
            )
        except curl.exceptions.RequestException as exc:
            # Como no ``requests``: proxy sem esquema é HTTP, e o SOCKS é conexão comum, sem ``ProxyError``.
            via_proxy = proxy is not None and not proxy.lower().startswith("socks")
            equivalente = _erro_do_requests(exc, curl.exceptions, via_proxy=via_proxy)
            if equivalente is None:
                raise
            queda = _queda_antes_da_resposta(exc) if equivalente is requests.ConnectionError else None
            raise equivalente(queda or str(exc), request=request) from exc
        return self.build_response(request, _como_urllib3(resposta))

    def close(self) -> None:
        """Fecha a sessão do ``curl_cffi``, se ela chegou a ser criada."""
        if self._sessao_curl is not None:
            self._sessao_curl.close()
            self._sessao_curl = None
        super().close()


def _erro_do_requests(
    exc: Exception, erros: ModuleType, *, via_proxy: bool
) -> type[requests.RequestException] | None:
    """A exceção do ``requests`` que o ``HTTPAdapter`` padrão levantaria no lugar de ``exc``, do ``curl_cffi``.

    O ``curl_cffi`` (0.7.3 a 0.17) levanta ``Timeout`` puro para o código 28 do
    curl, na conexão e na leitura, e nunca as subclasses ``ConnectTimeout`` e
    ``ReadTimeout``. A fase sai da resposta parcial presa ao erro: o curl só
    preenche ``primary_ip`` depois de abrir a conexão. Com proxy HTTP, a
    conexão é com o proxy, e a falha antes de abri-la, ou o túnel recusado
    (código 7, como o ``CONNECT`` respondido com 407), é ``ProxyError``, como
    no ``requests``. Ficam trocados entre ``ConnectionError`` e
    ``ProxyError``, que têm a mesma repetição e o mesmo motivo de falha, o
    proxy HTTP sem túnel que fecha sem responder e o que fecha durante o
    ``CONNECT``; com proxy SOCKS, o timeout depois de conectar ao proxy sai
    ``ReadTimeout`` (limites em ``docs/_dev/tls-navegador.md``).
    O reset depois dos cabeçalhos (código 56 com status recebido) e, em
    HTTP/2, o stream reiniciado depois deles (92 com status) são
    ``ChunkedEncodingError``, como a queda no meio do corpo no urllib3.
    Devolve ``None`` para erro de configuração (URL inválida, navegador a
    imitar desconhecido), que sobe como veio.
    """
    # A resposta parcial presa ao erro: ``primary_ip`` diz se a conexão se abriu, e
    # ``status_code``, ``0`` antes dos cabeçalhos, se eles chegaram.
    parcial = getattr(exc, "response", None)
    conectou = bool(getattr(parcial, "primary_ip", ""))
    recebeu_status = bool(getattr(parcial, "status_code", 0))
    codigo = getattr(exc, "code", 0)
    falhou_no_proxy = not conectou or codigo == _CURLE_COULDNT_CONNECT
    if via_proxy and falhou_no_proxy and isinstance(exc, (erros.Timeout, erros.ConnectionError)):
        return requests.exceptions.ProxyError
    if isinstance(exc, erros.Timeout):
        return requests.ReadTimeout if conectou else requests.ConnectTimeout
    if codigo == _CURLE_BAD_CONTENT_ENCODING:
        return requests.exceptions.ContentDecodingError
    if codigo in _CORTE_DEPOIS_DOS_CABECALHOS and recebeu_status and not isinstance(exc, erros.ProxyError):
        # Corte depois dos cabeçalhos: o urllib3 o entrega como corpo incompleto.
        return requests.exceptions.ChunkedEncodingError
    # Na ordem: ``SSLError`` é subclasse de ``ConnectionError``.
    equivalentes: tuple[tuple[type | tuple[type, ...], type[requests.RequestException]], ...] = (
        (erros.ProxyError, requests.exceptions.ProxyError),
        (erros.SSLError, requests.exceptions.SSLError),
        ((erros.IncompleteRead, erros.ChunkedEncodingError), requests.exceptions.ChunkedEncodingError),
        # No curl_cffi, HTTPError é transporte (erro de HTTP/2, 16 ou 92), não status.
        ((erros.ConnectionError, erros.HTTPError), requests.ConnectionError),
    )
    for tipos, equivalente in equivalentes:
        if isinstance(exc, tipos):
            return equivalente
    # Código do curl sem classe própria chega como RequestException puro; as subclasses
    # restantes são de configuração.
    return requests.ConnectionError if exc.__class__ is erros.RequestException else None


def _queda_antes_da_resposta(exc: Exception) -> OSError | None:
    """A causa que o urllib3 daria à conexão que o servidor fechou antes de responder, ou ``None``.

    É o ``args[0]`` que :func:`~juscraper.core.http.conexao_fechada_pelo_servidor`
    lê para repetir o GET uma vez. O servidor que aceita e fecha sem responder
    sai do curl como 52 e, no urllib3, ``RemoteDisconnected``; o reset antes
    dos cabeçalhos, 56 e ``ConnectionResetError``; o reset que pega o pedido
    ainda saindo, 55 e ``ConnectionResetError`` ou ``BrokenPipeError`` (medido
    em 15/12/2026 em HTTP/1.1, com o ``curl_cffi`` 0.7.3 e 0.17 contra
    ``127.0.0.1``; em HTTP/2, o reset TCP antes da resposta também sai 56).
    O 56 também cobre outra falha de leitura antes do status, que ganha a
    mesma repetição, e o fechamento de HTTP/2 que sai 16 ou 92 fica sem causa:
    ver os limites em ``docs/_dev/tls-navegador.md``. Só recebe o que
    :func:`_erro_do_requests` traduziu em ``requests.ConnectionError``: o 56
    depois dos cabeçalhos já saiu ``ChunkedEncodingError``.
    """
    causa = _CAUSA_DA_QUEDA.get(getattr(exc, "code", 0))
    return causa(str(exc)) if causa else None


def _como_urllib3(resposta: CurlResponse) -> HTTPResponse:
    """A resposta do ``curl_cffi`` como a ``HTTPResponse`` que ``HTTPAdapter.build_response`` consome.

    O ``curl_cffi`` já descomprimiu o corpo: sem ``Content-Encoding``, o
    ``urllib3`` não tenta descomprimir de novo, e sem ``Content-Length``, que
    mede o corpo comprimido, não acusa leitura incompleta.
    """
    cabecalhos = HTTPHeaderDict()
    for chave, valor in resposta.headers.multi_items():
        if chave.lower() not in ("content-encoding", "content-length"):
            cabecalhos.add(chave, cast(str, valor))
    return HTTPResponse(
        body=io.BytesIO(resposta.content),
        headers=cabecalhos,
        status=resposta.status_code,
        reason=resposta.reason,
        preload_content=False,
    )


def _importar_curl_cffi(tribunal: str | None = None) -> ModuleType:
    """O módulo ``curl_cffi.requests``, ou ``ExtraAusenteError`` com a instrução de instalação."""
    with importando_extra(ExtraAusenteError(
        "curl_cffi",
        "tls",
        uso="esta consulta",
        tribunal=tribunal,
        complemento="O anti-bot do portal não responde a clientes sem TLS de navegador.",
    )):
        return importlib.import_module("curl_cffi.requests")


def tls_navegador_disponivel() -> bool:
    """Diz se o ``curl_cffi`` (extra ``juscraper[tls]``) pode ser importado.

    O ``curl_cffi`` instalado que não carrega (uma dependência quebrada) também
    dá ``False``, com um aviso que nomeia o erro: quem pergunta segue com o
    ``requests``, como sem o extra.
    """
    try:
        importlib.import_module("curl_cffi.requests")
    except ImportError as exc:
        if not falta_o_pacote(exc, "curl_cffi"):
            avisar(f"O curl_cffi está instalado, mas não carrega ({exc}); a consulta segue sem o TLS de navegador.")
        return False
    return True


def montar_tls_navegador(session: requests.Session, bases: list[str], tribunal: str | None = None) -> None:
    """Monta :class:`TLSNavegadorAdapter` em ``session`` para as URLs que começam com cada base.

    ``tribunal`` abre a mensagem do ``ExtraAusenteError`` quando o extra falta.
    """
    adapter = TLSNavegadorAdapter(tribunal)
    for base in bases:
        session.mount(base.rstrip("/") + "/", adapter)
