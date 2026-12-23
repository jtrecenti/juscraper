"""A sessão HTTP de todo pedido do pacote: prazo total do pedido e recusa da compressão que o urllib3 não descomprime.

:func:`nova_sessao` cria a :class:`SessaoComPrazo` com o gancho
:func:`conferir_compressao`; o retry e os perfis ficam em
:class:`~juscraper.core.http.HTTPScraper`, que a usa.
"""
from __future__ import annotations

import math
import numbers
import threading
import time
from typing import Any, TypeVar

import requests
from requests.adapters import BaseAdapter
from urllib3.response import HTTPResponse

from juscraper.core.exceptions import PrazoTotalEsgotadoError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_COMPRESSAO_NAO_SUPORTADA, ErroComMotivo
from juscraper.core.thread_interrompivel import PrazoDoWorkerEsgotadoError, rodar_em_thread_interrompivel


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
