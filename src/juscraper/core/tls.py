"""Adaptadores do ``requests`` que mudam o TLS da conexão.

* :class:`ContextoTLSAdapter`: base dos adaptadores com contexto TLS próprio
  (cifras, versão mínima), na conexão direta e via proxy.
* :class:`TLSNavegadorAdapter`: entrega a requisição ao ``curl_cffi`` imitando
  o Chrome, para portais cujo anti-bot filtra pela impressão digital TLS; a
  sessão do raspador continua sendo uma ``requests.Session``, com o retry e os
  motivos de falha de :class:`~juscraper.core.http.HTTPScraper`. O
  ``curl_cffi`` é o extra opcional ``juscraper[tls]``, importado só na primeira
  requisição. Os testes de ``tests/test_extras_reais.py`` (``curl_cffi`` de
  verdade) e de ``tests/trf3/test_tls_unit.py`` (falso) conferem a paridade com
  o ``HTTPAdapter`` padrão.
"""
from __future__ import annotations

import importlib
import io
import ssl
from abc import ABC, abstractmethod
from http.client import RemoteDisconnected
from types import ModuleType
from typing import TYPE_CHECKING, Any, ClassVar, cast

import requests
from requests.adapters import HTTPAdapter
from requests.utils import select_proxy
from urllib3 import HTTPHeaderDict, HTTPResponse, PoolManager

from ..common.avisos import avisar
from .exceptions import ExtraAusenteError, falta_o_pacote, importando_extra

if TYPE_CHECKING:
    from curl_cffi import CurlOpt
    from curl_cffi.requests import HttpMethod, ProxySpec
    from curl_cffi.requests import Response as CurlResponse
    from curl_cffi.requests import Session as CurlSession


class ContextoTLSAdapter(HTTPAdapter, ABC):
    """Base dos adaptadores que trocam o contexto TLS da conexão.

    A subclasse define :meth:`contexto_ssl`. O contexto vale nos dois caminhos
    do ``requests``: o pool de ``init_poolmanager``, da conexão direta, e o
    ``ProxyManager`` que ``proxy_manager_for`` monta quando há ``HTTPS_PROXY``.
    Sobrescrever só ``init_poolmanager`` deixa a conexão via proxy com o
    contexto padrão, e o handshake que o adaptador existe para consertar
    volta a falhar.
    """

    @abstractmethod
    def contexto_ssl(self) -> ssl.SSLContext:
        """Contexto TLS de um pool novo.

        O ``requests`` o pede dentro do ``__init__`` do adaptador e ao
        recriá-lo por ``pickle`` ou ``copy``, antes de qualquer atributo da
        instância existir: o contexto não pode depender deles.
        """

    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        """Monta o pool da conexão direta com :meth:`contexto_ssl`."""
        kwargs["ssl_context"] = self.contexto_ssl()
        super().init_poolmanager(*args, **kwargs)

    def proxy_manager_for(self, proxy: str, **proxy_kwargs: Any) -> PoolManager:
        """Monta o ``ProxyManager`` de ``proxy`` com :meth:`contexto_ssl`."""
        # O requests chama este método a cada requisição e guarda o manager por proxy em
        # self.proxy_manager; só o primeiro uso de cada proxy precisa montar o contexto.
        if proxy not in self.proxy_manager and "ssl_context" not in proxy_kwargs:
            proxy_kwargs["ssl_context"] = self.contexto_ssl()
        manager: PoolManager = super().proxy_manager_for(proxy, **proxy_kwargs)
        return manager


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

    Os cookies ficam na sessão do ``curl_cffi`` e não aparecem em
    ``session.cookies``. Erros de transporte viram as exceções equivalentes do
    ``requests``; erros de configuração sobem como vieram. ``stream`` e
    ``cert`` são ignorados.
    """

    #: O ``curl_cffi`` já limita a transferência inteira pela soma do ``timeout`` (conexão mais
    #: leitura), menor que o prazo total da ``SessaoComPrazo``: o pedido sai na thread de quem chama,
    #: e a sessão do curl, que não é thread-safe, não é usada por uma thread que ficou para trás.
    limita_o_pedido_inteiro: ClassVar[bool] = True

    def __init__(self, tribunal: str | None = None) -> None:
        """Cria o adapter sem importar o ``curl_cffi``; ``tribunal`` abre a mensagem do ``ExtraAusenteError``."""
        super().__init__()
        self._tribunal = tribunal
        self._sessao_curl: CurlSession | None = None

    def send(self, request: requests.PreparedRequest, *_args: object, **kwargs: object) -> requests.Response:
        """Envia ``request`` pelo ``curl_cffi`` com o ``timeout``, o ``verify`` e o proxy que o ``requests`` escolheu.

        Raises:
            ExtraAusenteError: Quando o extra ``juscraper[tls]`` não está instalado.
            requests.RequestException: A exceção que o ``HTTPAdapter`` padrão levantaria
                (ver :func:`_erro_do_requests`).
        """
        curl = _importar_curl_cffi(self._tribunal)
        if self._sessao_curl is None:
            self._sessao_curl = curl.Session(impersonate=IMPERSONATE)
        url = request.url or ""
        proxy = select_proxy(url, cast("dict[str, str]", kwargs.get("proxies") or {}))
        # Opção da sessão, aplicada a cada pedido: o 0.7.3 não aceita ``curl_options`` por pedido.
        # Por isso dois pedidos simultâneos pelo mesmo adapter (threads) podem trocar o NOPROXY um do outro:
        # quem paraleliza monta um adapter por thread.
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

    O ``curl_cffi`` levanta ``Timeout`` puro na conexão e na leitura; a fase sai
    do ``primary_ip`` da resposta parcial, que o curl só preenche depois de
    abrir a conexão. Devolve ``None`` para erro de configuração (URL inválida,
    navegador a imitar desconhecido), que sobe como veio.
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

    Vai em ``args[0]``, onde :func:`~juscraper.core.http.conexao_fechada_pelo_servidor`
    a lê para repetir o GET uma vez. Só recebe o que :func:`_erro_do_requests`
    traduziu em ``requests.ConnectionError``.
    """
    causa = _CAUSA_DA_QUEDA.get(getattr(exc, "code", 0))
    return causa(str(exc)) if causa else None


def _como_urllib3(resposta: CurlResponse) -> HTTPResponse:
    """A resposta do ``curl_cffi`` como a ``HTTPResponse`` que ``HTTPAdapter.build_response`` consome.

    Tira ``Content-Encoding`` e ``Content-Length``: o corpo já vem descomprimido,
    e o ``urllib3`` o descomprimiria de novo ou acusaria leitura incompleta.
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

    O ``curl_cffi`` instalado que não carrega também dá ``False``, com um aviso
    que nomeia o erro.
    """
    try:
        importlib.import_module("curl_cffi.requests")
    except ImportError as exc:
        if not falta_o_pacote(exc, "curl_cffi"):
            avisar(f"O curl_cffi está instalado, mas não carrega ({exc}); a consulta segue sem o TLS de navegador.")
        return False
    return True


def montar_tls_navegador(session: requests.Session, bases: list[str], tribunal: str | None = None) -> None:
    """Monta :class:`TLSNavegadorAdapter` em ``session`` para as URLs que começam com cada base."""
    adapter = TLSNavegadorAdapter(tribunal)
    for base in bases:
        session.mount(base.rstrip("/") + "/", adapter)
