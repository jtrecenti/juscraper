"""Motivo de falha por linha, em vocabulário fechado.

Scrapers que devolvem uma linha por item mesmo quando a requisição do item
falha (conteúdo ``None``) registram o motivo em :data:`COLUNA_MOTIVO_FALHA`,
preenchida por :func:`motivo_falha` a partir da exceção capturada. Linha sem
falha leva ``None``.

O vocabulário separa ``timeout`` (leitura lenta: o ``timeout`` do perfil pode
estar curto) de ``conexao`` (host inalcançável, ou conexão que cai no meio do
corpo) e de ``retry_esgotado_<status>`` (o servidor respondeu, mas com status
retentável até o fim das tentativas).
``json_invalido`` cobre o corpo que não é o JSON esperado: corpo que não é
JSON (``InvalidJSONResponseError`` e o ``requests.JSONDecodeError`` de
``Response.json()``) e JSON na forma errada (lista no lugar de objeto,
contagem sem inteiro).
``nao_encontrado`` é o processo que a fonte declara ausente por um sinal medido
dela; cada scraper documenta que sinal é esse e o passa ao aviso agregado
(``sinal_nao_encontrado`` de :func:`avisar_falhas`).
``bloqueio_anti_bot`` é o desafio ou bloqueio de um bot manager (Akamai,
CloudFront, AWS WAF, F5) que derrubou a requisição da linha.
``captcha_esgotado`` é o captcha que o portal recusou em todas as tentativas.
``limite_de_requisicoes`` é a recusa por excesso de requisições que não vem em
status HTTP retentável.
``erro_de_gravacao`` é o arquivo que chegou mas não pôde ser gravado em disco.
``resposta_parcial`` é a resposta que a fonte declara incompleta.
"""
from __future__ import annotations

import contextlib
import enum
import logging
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass
from functools import partial
from types import TracebackType
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Protocol, Self, TypeGuard, TypeVar, cast

import requests

if TYPE_CHECKING:
    import pandas as pd

    from juscraper.utils.pagination.retomada import Retomada

from juscraper.core.avisos import avisar
from juscraper.core.celula import rotulo_da_celula
from juscraper.core.exceptions import (
    BloqueioAntiBotWarning,
    BotChallengeBlockedError,
    CaptchaEsgotadoError,
    ColetaParcialError,
    CredencialRecusadaError,
    FalhaDeAutenticacaoError,
    InvalidJSONResponseError,
    PaginaInesperadaError,
    PastaRecusadaError,
    RetryExhaustedError,
)
from juscraper.core.intervalo import IntervaloEntrePedidos

logger = logging.getLogger(__name__)

COLUNA_MOTIVO_FALHA = "motivo_falha"
"""Nome da coluna de motivo de falha nos DataFrames com uma linha por item."""

MOTIVO_NAO_ENCONTRADO = "nao_encontrado"
"""Motivo do processo que a fonte declara ausente.

É motivo, e não resposta com motivo ``None``, porque nem todo método tem onde
dizer "não encontrado": uma lista de documentos vazia se confundiria com
processo sem peças. Entra no aviso agregado como os demais motivos, e o
scraper passa a :func:`avisar_falhas` a frase que diz qual sinal da fonte leu
(``sinal_nao_encontrado``), em vez de montá-la à parte.
"""

MOTIVO_SEM_ACORDAO = "sem_acordao"
"""Processo encontrado, mas sem documento de acórdão acessível na data pedida.

Usado pelo download do inteiro teor pela movimentação do eSAJ.
"""

MOTIVO_NAO_PDF = "nao_pdf"
"""O servidor respondeu ao pedido de PDF com outra coisa; nada foi gravado."""

MOTIVO_RESPOSTA_INESPERADA = "resposta_inesperada"
"""Página HTML fora do formato conhecido, no lugar da que o fluxo espera.

É o motivo de :class:`~juscraper.core.exceptions.PaginaInesperadaError`.

Também é o motivo de erro do item sem motivo próprio no vocabulário, por
:func:`motivo_falha_ou_inesperada`, para que a linha siga no lote em vez de
derrubá-lo.
"""

MOTIVO_ENTRADA_INVALIDA = "entrada_invalida"
"""A linha de entrada não traz um valor utilizável (número CNJ, data); nada foi pedido à fonte."""

MOTIVO_BLOQUEIO_ANTI_BOT = "bloqueio_anti_bot"
"""Um bot manager desafiou ou bloqueou a requisição (:class:`BotChallengeBlockedError`).

Vira linha, e não erro, para que um desafio no meio do lote não descarte as
linhas já processadas (#471). O bloqueio costuma valer para a sessão inteira,
então as linhas seguintes tendem a sair com este motivo também: aguardar
alguns minutos ou trocar de IP antes de pedir de novo só as que falharam.
"""

MOTIVO_CAPTCHA_ESGOTADO = "captcha_esgotado"
"""O portal recusou o captcha resolvido em todas as tentativas (:class:`CaptchaEsgotadoError`).

Depois de várias consultas seguidas assim, o resolvedor está errando
sistematicamente: o scraper pode encerrar o lote, e as linhas seguintes saem
com este motivo sem nova consulta.
"""

MOTIVO_LIMITE_DE_REQUISICOES = "limite_de_requisicoes"
"""O serviço recusou o pedido por excesso de requisições, em resposta que não é status retentável.

Usado pelo inteiro teor do TSE, que recusa em HTTP 200 com texto. Basta
esperar e pedir de novo só as linhas que falharam.
"""

MOTIVO_ERRO_DE_GRAVACAO = "erro_de_gravacao"
"""O arquivo foi baixado, mas gravá-lo falhou (disco cheio, pasta sem permissão).

É o :class:`~juscraper.core.download.ErroDeGravacaoError` nos downloads em
lote de :mod:`juscraper.core.lote`. O erro de disco tende a se repetir no
arquivo seguinte, então o lote para na linha que falhou, e as seguintes saem
com este motivo, sem pedido. O download ``cpopg`` e ``cposg`` do TJSP usa o
mesmo motivo, mas segue o lote (``docs/_dev/esaj.md`` > **Limites conhecidos do
download cpopg e cposg**).
"""

MOTIVO_RESPOSTA_PARCIAL = "resposta_parcial"
"""A fonte respondeu, mas declara a resposta incompleta: o Elasticsearch do DataJud com shard falho ou ``timed_out``.

O que veio pode estar menor que o real (uma contagem), e não entra no
resultado como se fosse completo. É passageiro: repetir pode trazer a
resposta inteira.
"""

MOTIVO_COMPRESSAO_NAO_SUPORTADA = "compressao_nao_suportada"
"""A resposta veio comprimida numa codificação que a instalação não descomprime (``br`` sem o brotli, por exemplo).

É o motivo de :class:`~juscraper.core.http.CompressaoNaoSuportadaError`. Sem
ele, o corpo comprimido seria lido como texto e a linha sairia
``resposta_inesperada``, sem dizer a causa. Instalar o pacote que a mensagem
indica e pedir de novo só as linhas que falharam resolve.
"""

MOTIVOS_FALHA: tuple[str, ...] = (
    "http_<status>",
    "retry_esgotado_<status>",
    "timeout",
    "conexao",
    "json_invalido",
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_SEM_ACORDAO,
    MOTIVO_NAO_PDF,
    MOTIVO_RESPOSTA_INESPERADA,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_CAPTCHA_ESGOTADO,
    MOTIVO_LIMITE_DE_REQUISICOES,
    MOTIVO_ERRO_DE_GRAVACAO,
    MOTIVO_RESPOSTA_PARCIAL,
    MOTIVO_COMPRESSAO_NAO_SUPORTADA,
)
"""Valores possíveis de :data:`COLUNA_MOTIVO_FALHA`; ``<status>`` é o código HTTP."""

MOTIVOS_DEFINITIVOS: frozenset[str] = frozenset({MOTIVO_NAO_ENCONTRADO, MOTIVO_SEM_ACORDAO, MOTIVO_ENTRADA_INVALIDA})
"""Os motivos que repetir a consulta não muda: o item gravado com um deles não é pedido de novo na retomada.

Os demais (falha de rede, de status, bloqueio, captcha, resposta fora do
formato) são passageiros, e a retomada pede o item outra vez.
"""

STATUS_TOKEN_INVALIDO = 401
"""Status da credencial de quem usa recusada, que interrompe o lote em vez de virar linha de falha.

Nos raspadores que pedem com a credencial de quem usa (DataJud, PDPJ, JusBR),
401 indica token ausente, expirado ou inválido, e sai
:class:`~juscraper.core.exceptions.CredencialRecusadaError`
(``HTTPScraper.credencial_de_quem_usa``). O erro vale para todas as
requisições seguintes, então engoli-lo produziria um DataFrame inteiro de
conteúdo ``None`` sem que o usuário percebesse que precisa renovar o token.
Nos demais, o 401 é da sessão que o portal abre, e vira a linha do item.
O 403 fica de fora de propósito: com token válido, a API da PDPJ pode negar um
documento só (um sigiloso, por exemplo), e propagar descartaria o lote inteiro.
"""

STATUS_CONSULTA_FALHA = "Falha na consulta"
"""Valor de ``status_consulta`` na linha de ``cpopg`` cuja requisição falhou.

O mesmo nos scrapers da PDPJ, para que um filtro por falha funcione igual nos
dois. A linha traz o motivo em :data:`COLUNA_MOTIVO_FALHA`.
"""

EXEMPLOS_NO_AVISO = 3
"""Quantas falhas o aviso agregado e a nota do 401 citam; as demais entram só na contagem."""


class ErroComMotivo(Exception):
    """Base das exceções com motivo de falha próprio, no atributo de classe ``motivo``.

    :func:`motivo_falha_ou_inesperada` devolve o ``motivo`` da classe, e os
    downloads em lote de :mod:`juscraper.core.lote` convertem toda
    ``ErroComMotivo`` em linha de falha. Cada exceção herda esta base junto com
    a que já tem (``OSError``, ``ValueError``, ``RuntimeError``), e
    ``isinstance`` com a base original continua valendo.

    Cada exceção levantada define o seu ``motivo``, um valor de
    :data:`MOTIVOS_FALHA`. A base de uma família (``AcordaoIndisponivelError``,
    ``DocumentoIndisponivelError``) deixa o ``motivo`` para cada subclasse e não
    é levantada; se for, sai com o :data:`MOTIVO_RESPOSTA_INESPERADA` daqui, em
    vez de derrubar o lote.
    """

    motivo: ClassVar[str] = MOTIVO_RESPOSTA_INESPERADA


class EntradaInvalidaError(ValueError, ErroComMotivo):
    """Base de "o valor da linha de entrada não serve para o pedido"; nada é pedido à fonte.

    É ``ValueError`` porque é erro de argumento no método de um item; o lote o
    converte em linha com :data:`MOTIVO_ENTRADA_INVALIDA`. Cada raspador
    levanta a sua subclasse, com o nome público dele (``CodigoInvalidoError``
    do TSE, ``EnderecoInvalidoError`` do STM, ``EntradaInvalidaError`` do
    eSAJ); ``except`` com esta base pega todas.
    """

    motivo = MOTIVO_ENTRADA_INVALIDA


class ErroQueEncerra(ErroComMotivo):
    """Base da :class:`ErroComMotivo` que vale também para os itens seguintes: encerra o laço em que ocorre.

    É o :data:`Destino.ENCERRA` de :func:`destino_da_falha`, com o
    :class:`~juscraper.core.exceptions.BotChallengeBlockedError`. São o erro
    de disco (:class:`~juscraper.core.download.ErroDeGravacaoError`) e o
    erro da família que para as peças de um processo
    (:class:`~juscraper.core.pecas.PecasEncerradasError`).

    O ``motivo`` de cada subclasse com ``encerra_o_lote`` está em
    :data:`MOTIVOS_QUE_ENCERRAM`, conferido na definição dela: o item que
    sai com ele encerra o lote, também quando a falha virou linha mais
    dentro. A que encerra só o laço de dentro (as peças de um processo)
    desliga ``encerra_o_lote``.
    """

    encerra_o_lote: ClassVar[bool] = True

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Reprova, na definição, a subclasse que encerra o lote com motivo fora de :data:`MOTIVOS_QUE_ENCERRAM`."""
        super().__init_subclass__(**kwargs)
        if cls.encerra_o_lote and cls.motivo not in MOTIVOS_QUE_ENCERRAM:
            msg = f"{cls.__name__} encerra o lote: ponha o motivo {cls.motivo!r} em MOTIVOS_QUE_ENCERRAM."
            raise TypeError(msg)


class Destino(enum.Enum):
    """O que o laço faz com a falha de um item: o eixo (a) da matriz de :func:`destino_da_falha`."""

    LINHA = "linha"
    """A falha vira a linha do item, com o motivo de :func:`motivo_falha_ou_inesperada`, e o laço segue."""

    ENCERRA = "encerra"
    """O laço para: os itens seguintes saem com o motivo da falha, sem pedido, e o parcial volta."""

    PROPAGA = "propaga"
    """A falha sobe como veio, sem virar linha nem ``ColetaParcialError``: todo item seguinte a encontraria."""


def destino_da_falha(exc: BaseException) -> Destino:
    """O destino da falha ``exc`` de um item num laço (lote, peças, páginas): a matriz de falhas do pacote.

    Ambiente, autenticação, pasta recusada, coleta parcial e interrupção propagam. Bloqueio
    anti-bot e :class:`ErroQueEncerra` encerram o laço. As demais viram linha.
    Em laços de páginas, :func:`repetir_resolve` decide se cabe coleta parcial.
    A tabela de casos está em **Matriz de falhas** em ``docs/_dev/falhas.md``.
    """
    if not isinstance(exc, Exception) or isinstance(
        exc, (ImportError, FalhaDeAutenticacaoError, PastaRecusadaError, ColetaParcialError)
    ):
        return Destino.PROPAGA
    if isinstance(exc, (BotChallengeBlockedError, ErroQueEncerra)):
        return Destino.ENCERRA
    return Destino.LINHA


def falha_propaga(exc: BaseException) -> bool:
    """Diz se a falha deve subir como veio."""
    return destino_da_falha(exc) is Destino.PROPAGA


def falha_vira_linha(exc: BaseException) -> bool:
    """Diz se :func:`destino_da_falha` manda ``exc`` virar linha (:data:`Destino.LINHA`): perde só o item.

    É o ``except`` que guarda a falha no item e deixa subir o resto (a que
    propaga e a que encerra o laço), como a leitura de um arquivo baixado.
    """
    return destino_da_falha(exc) is Destino.LINHA


def repetir_resolve(exc: BaseException) -> bool:
    """Diz se repetir a chamada pode dar outro resultado para a falha ``exc``: o eixo (b) da matriz de falhas.

    Não resolve a falha que propaga (repetir encontra o mesmo ambiente, o
    mesmo token e a mesma pasta), salvo a interrupção manual e a falha de
    autenticação ``passageira`` (o SSO do PJe fora do ar), nem a de motivo
    definitivo (:data:`MOTIVOS_DEFINITIVOS`). O resto pode passar numa nova
    chamada: falha de rede, de status, bloqueio, disco cheio, resposta fora
    do formato.

    Decide a coleta parcial e a nota de :mod:`juscraper.utils.pagination.retomada`
    (repita a mesma chamada, com a mesma ``retomada=``) e o
    ``ColetaParcialError`` do laço de páginas. A nova tentativa imediata
    (a política HTTP, a do TJSP) tem regra própria, mais estreita: só
    repete na hora o que esta função aceita.
    """
    if not isinstance(exc, Exception):
        return True
    destino = destino_da_falha(exc)
    if destino is Destino.PROPAGA:
        return isinstance(exc, FalhaDeAutenticacaoError) and exc.passageira
    return destino is Destino.ENCERRA or motivo_falha_ou_inesperada(exc) not in MOTIVOS_DEFINITIVOS


MOTIVOS_QUE_ENCERRAM: frozenset[str] = frozenset({MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_ERRO_DE_GRAVACAO})
"""Os motivos do item que encerram o lote em :func:`consultar_em_lote`: os das falhas que valem para os itens seguintes.

São os motivos das exceções de :data:`Destino.ENCERRA`: o do
:class:`~juscraper.core.exceptions.BotChallengeBlockedError` e o de cada
:class:`ErroQueEncerra` com ``encerra_o_lote`` (o erro de gravação), que a
definição da classe confere. Fica de fora a que só para as peças do processo
(:class:`~juscraper.core.pecas.PecasEncerradasError`). O item que chega ao
lote só com o motivo, porque a falha virou linha mais dentro (a peça gravada
num disco cheio), encerra o lote por aqui.
"""


def motivo_que_encerra(motivos: Iterable[str | None]) -> str | None:
    """O primeiro de ``motivos`` em :data:`MOTIVOS_QUE_ENCERRAM`; ``None`` sem nenhum.

    É o motivo do item cujas linhas trazem cada uma o seu motivo (os
    documentos de um processo), para que o lote encerre no bloqueio de uma delas.
    """
    return next((motivo for motivo in motivos if motivo in MOTIVOS_QUE_ENCERRAM), None)


def motivo_de_varios_pedidos(*motivos: str | None) -> str | None:
    """O motivo da linha feita de vários pedidos (o texto e o binário de um documento).

    É o que encerra o lote, se algum encerra, para o bloqueio no segundo pedido
    não ficar atrás da falha do primeiro; senão, o primeiro que não é ``None``.
    """
    return motivo_que_encerra(motivos) or next((motivo for motivo in motivos if motivo is not None), None)


_MOTIVO_POR_TIPO: tuple[tuple[tuple[type[BaseException], ...], str], ...] = (
    ((InvalidJSONResponseError, requests.JSONDecodeError), "json_invalido"),
    # A conexão que cai no meio do corpo é a mesma falha da que não se abre.
    ((requests.ConnectionError, requests.exceptions.ChunkedEncodingError), "conexao"),
    ((requests.Timeout,), "timeout"),
    ((BotChallengeBlockedError,), MOTIVO_BLOQUEIO_ANTI_BOT),
    # Corpo comprimido que não descomprime: a conexão entregou tudo (a queda
    # no meio do gzip sai ChunkedEncodingError), mas a resposta é inválida.
    ((requests.exceptions.ContentDecodingError, PaginaInesperadaError), MOTIVO_RESPOSTA_INESPERADA),
)
"""Motivo das exceções sem status, na ordem em que :func:`motivo_falha` testa."""


def motivo_falha(exc: BaseException) -> str:
    """Traduz a exceção de uma requisição no motivo de falha da linha.

    A ordem dos testes importa: ``requests.ConnectTimeout`` herda de
    ``ConnectionError`` e de ``Timeout``, e sai ``conexao`` porque o teste de
    conexão vem antes.

    Args:
        exc: Exceção levantada por ``HTTPScraper._request_with_retry`` ou pela
            leitura do corpo.

    Returns:
        Um valor de :data:`MOTIVOS_FALHA`, com o status preenchido.

    Raises:
        TypeError: Para exceção fora do vocabulário (``TooManyRedirects``,
            ``InvalidURL``, erro de parse, ...) ou sem status HTTP onde ele é
            exigido. O chamador decide se a propaga; o helper não inventa motivo.
    """
    if isinstance(exc, RetryExhaustedError):
        if exc.status_code is None:
            raise TypeError("RetryExhaustedError sem status não tem motivo de falha.") from exc
        return f"retry_esgotado_{exc.status_code}"
    if isinstance(exc, requests.HTTPError):
        if exc.response is None:
            raise TypeError("HTTPError sem resposta não tem motivo de falha.") from exc
        return f"http_{exc.response.status_code}"
    for tipos, motivo in _MOTIVO_POR_TIPO:
        if isinstance(exc, tipos):
            return motivo
    raise TypeError(f"Exceção sem motivo de falha no vocabulário: {type(exc).__name__}.") from exc


def motivo_falha_ou_inesperada(exc: BaseException) -> str:
    """Motivo de falha da linha cujo item levantou ``exc``; :data:`MOTIVO_RESPOSTA_INESPERADA` fora do vocabulário.

    É o único lugar que escolhe o motivo pela exceção, e serve a quem converte
    qualquer erro de um item em linha de falha. Têm motivo próprio, nesta ordem:

    - a :class:`ErroComMotivo`, pelo ``motivo`` da classe;
    - :class:`CaptchaEsgotadoError`, que sai :data:`MOTIVO_CAPTCHA_ESGOTADO`;
    - as de :func:`motivo_falha`, menos as que ele recusa (``RetryExhaustedError``
      sem status, ``HTTPError`` sem resposta).

    O motivo não decide o destino da falha: :func:`destino_da_falha` diz se ela
    vira linha, encerra o laço ou propaga.
    """
    if isinstance(exc, ErroComMotivo):
        return exc.motivo
    if isinstance(exc, CaptchaEsgotadoError):
        return MOTIVO_CAPTCHA_ESGOTADO
    with contextlib.suppress(TypeError):
        return motivo_falha(exc)
    return MOTIVO_RESPOSTA_INESPERADA


def motivo_do_item(exc: BaseException) -> str:
    """O motivo da falha ``exc`` de um item no laço de itens; levanta ``exc`` quando :func:`falha_propaga`.

    É o ``except`` de cada item: a falha que propaga (o ``ImportError``, a
    falha de autenticação, a interrupção) sobe como veio; a outra vira o
    motivo de :func:`motivo_falha_ou_inesperada`, e o laço decide o resto
    pelo motivo (o de :data:`MOTIVOS_QUE_ENCERRAM` encerra o lote em
    :func:`consultar_em_lote`).

    Raises:
        BaseException: A própria ``exc``, quando propaga.
    """
    if falha_propaga(exc):
        raise exc
    return motivo_falha_ou_inesperada(exc)


class FalhaDoItem:
    """O ``except`` de cada item do laço, num lugar só: a falha vira ``falha.motivo`` e o laço segue.

    Use por :func:`capturar_falha_do_item`. A falha que propaga
    (:func:`falha_propaga`) sobe como veio, porque o motivo vem de
    :func:`motivo_do_item` (ou do ``motivo_de`` que o chamador passa no lugar
    dele, que também levanta a que propaga). O bloco que retorna dentro do
    ``with`` retorna normalmente; o código depois do ``with`` só roda quando o
    bloco falhou. O ``__exit__`` devolve ``bool`` para o mypy saber que o
    ``with`` pode engolir a exceção.

    Attributes:
        falhou: Se o bloco falhou.
        exc: A exceção do item. Só existe quando ``falhou``.
        motivo: O motivo da falha. Só existe quando ``falhou``.
    """

    exc: Exception
    motivo: str

    def __init__(self, motivo_de: Callable[[BaseException], str] | None = None) -> None:
        """Guarda o ``motivo_de`` (padrão: :func:`motivo_do_item`)."""
        self._motivo_de = motivo_de or motivo_do_item
        self.falhou = False

    def __enter__(self) -> Self:
        """Devolve ela mesma, para ``as falha``."""
        return self

    def __exit__(
        self, tipo: type[BaseException] | None, exc: BaseException | None, rastro: TracebackType | None,
    ) -> bool:
        """Guarda a falha do item e a engole; a que propaga, e o que não é ``Exception``, sobem."""
        if not isinstance(exc, Exception):
            return False
        try:
            motivo = self._motivo_de(exc)
        except Exception as erro:
            if erro is exc:
                return False  # a falha propaga: o ``with`` a levanta como veio
            raise
        self.falhou = True
        self.exc = exc
        self.motivo = motivo
        return True


def capturar_falha_do_item(motivo_de: Callable[[BaseException], str] | None = None) -> FalhaDoItem:
    """O gerenciador de contexto que guarda a falha de um item: ver :class:`FalhaDoItem`.

    Examples: Exemplo
        >>> with capturar_falha_do_item() as falha:
        ...     raise requests.ConnectionError("sem rede")
        >>> falha.motivo
        'conexao'
    """
    return FalhaDoItem(motivo_de)


def status_http(exc: BaseException) -> int | None:
    """O status da resposta de ``exc`` quando ele é ``HTTPError``; ``None`` para outra exceção e sem resposta."""
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return exc.response.status_code
    return None


def e_status(exc: BaseException, *status: int) -> bool:
    """Diz se ``exc`` é o ``HTTPError`` de um dos ``status`` (ver :func:`status_http`).

    Um conjunto de status entra desempacotado, como
    ``e_status(exc, *RETRYABLE_STATUSES)``.
    """
    return status_http(exc) in status


def e_token_invalido(exc: BaseException) -> TypeGuard[CredencialRecusadaError]:
    """Diz se ``exc`` é o 401 da credencial de quem usa (:class:`~juscraper.core.exceptions.CredencialRecusadaError`).

    O 401 dos raspadores sem credencial de quem usa é a sessão que o portal
    abre (o captcha do TJMG), e não entra: repetir a chamada abre outra.
    """
    return isinstance(exc, CredencialRecusadaError)


def notas_do_erro(exc: BaseException) -> list[str]:
    """As notas (``__notes__``) de ``exc``, como texto; lista vazia sem notas.

    Nota que não é ``str``, que o traceback aceita, sai pelo ``str`` dela, em
    vez de derrubar a mensagem que a cita.
    """
    notas = getattr(exc, "__notes__", None)
    return [str(nota) for nota in notas] if isinstance(notas, list | tuple) else []


def descrever_erro(exc: BaseException) -> str:
    """O ``repr`` de ``exc`` seguido das notas dele, para embutir o erro original no meio de uma frase.

    ``{exc!r}`` e ``str(exc)`` não mostram as notas (``__notes__``), e elas
    trazem o que o usuário precisa saber, como a pasta que ficou com os
    arquivos baixados ou as falhas anteriores ao 401. Toda mensagem que cita
    a exceção de uma janela, página ou busca a descreve por aqui. Sai sem o
    ponto final da última nota, que a frase de quem chama fecha. A barra
    invertida que o ``repr`` dobra volta a ser uma só, para o caminho do
    Windows citado no erro sair como o usuário o copia.
    """
    return " ".join([repr(exc).replace("\\\\", "\\"), *notas_do_erro(exc)]).rstrip(".")


def texto_do_erro(exc: BaseException) -> str:
    """O texto de ``exc`` seguido das notas dele, para repetir outro ``ColetaParcialError`` numa mensagem nova."""
    return " ".join([str(exc), *notas_do_erro(exc)])


def resumir_falhas(falhas: list[str], descricao: str) -> str:
    """Contagem e alguns exemplos das falhas, para o aviso e para a nota do 401.

    Args:
        falhas: Uma entrada por requisição que falhou, já com o item e o motivo.
        descricao: O que falhou, no plural, como ``"download(s) de documento"``.
    """
    return f"{len(falhas)} {descricao} falharam. Falhas: {'; '.join(exemplos_do_aviso(falhas))}."


def exemplos_do_aviso(itens: list[str]) -> list[str]:
    """Os :data:`EXEMPLOS_NO_AVISO` primeiros itens e, havendo mais, ``"e mais <n>"``."""
    exemplos = itens[:EXEMPLOS_NO_AVISO]
    if len(itens) > len(exemplos):
        exemplos = [*exemplos, f"e mais {len(itens) - len(exemplos)}"]
    return exemplos


def avisar_falhas(
    falhas: list[str],
    metodo: str,
    descricao: str,
    consequencia: str = "As linhas correspondentes saem com o conteúdo None.",
    *,
    sinal_nao_encontrado: str | None = None,
) -> None:
    """Emite um único ``UserWarning`` ao fim de uma coleta concluída.

    O aviso aponta para o código de quem chamou o método público, por
    :func:`juscraper.core.avisos.avisar`. Se alguma falha é
    ``bloqueio_anti_bot``, sai como :class:`BloqueioAntiBotWarning`, subclasse
    de ``UserWarning``.

    Args:
        falhas: Ver :func:`resumir_falhas`; cada entrada traz o motivo.
            Lista vazia não emite aviso.
        metodo: Nome qualificado do método público, que abre a mensagem.
        descricao: Ver :func:`resumir_falhas`.
        consequencia: Frase que fecha o aviso, dizendo onde a falha aparece no
            resultado.
        sinal_nao_encontrado: O sinal da fonte que dá :data:`MOTIVO_NAO_ENCONTRADO`,
            sem ponto final, como ``"o portal diz nao ter o numero"``. Quando
            alguma entrada termina nesse motivo, ``"nao_encontrado: <sinal>."``
            entra logo depois da lista de falhas, antes de ``consequencia``. O
            texto é do scraper, que documenta o sinal; ``None`` não acrescenta nada.
    """
    if not falhas:
        return
    bloqueio = any(MOTIVO_BLOQUEIO_ANTI_BOT in falha for falha in falhas)
    sinal = ""
    if sinal_nao_encontrado and any(falha.endswith(f": {MOTIVO_NAO_ENCONTRADO}") for falha in falhas):
        sinal = f" {MOTIVO_NAO_ENCONTRADO}: {sinal_nao_encontrado}."
    avisar(
        f"{metodo}: {resumir_falhas(falhas, descricao)}{sinal} {consequencia}",
        BloqueioAntiBotWarning if bloqueio else UserWarning,
    )


def anotar_falhas_anteriores(erro: FalhaDeAutenticacaoError, falhas: list[str], descricao: str) -> None:
    """Anexa ao erro que interrompeu o lote as falhas que vieram antes dele: ``"Antes <interrupcao>, <resumo>"``.

    A única fonte da nota, no 401 da credencial de quem usa (DataJud, PDPJ,
    JusBR) e na falha do SSO do PJe; o que interrompeu sai do atributo de
    classe ``interrupcao`` do erro ("do 401", "da falha do SSO"). Um
    ``warnings.warn`` durante a propagação, com avisos promovidos a erro
    (``-W error``), trocaria o erro por um ``UserWarning`` e esconderia a
    causa real. Por isso as falhas anteriores vão numa nota do próprio erro
    (``__notes__``), resumidas como no aviso agregado (:func:`resumir_falhas`).

    Args:
        erro: O erro que interrompeu o lote e sobe.
        falhas: Ver :func:`resumir_falhas`. Lista vazia não anota.
        descricao: Ver :func:`resumir_falhas`.
    """
    if falhas:
        erro.add_note(f"Antes {erro.interrupcao}, {resumir_falhas(falhas, descricao)}")


_Bruto = TypeVar("_Bruto")


def consultar_processo(
    buscar: Callable[[str], _Bruto | None],
    cnj: str,
    *,
    tribunal: str,
    logger: logging.Logger,
) -> tuple[_Bruto | None, str | None]:
    """``(bruto, motivo)`` da busca de um CNJ, com a falha no motivo (:func:`motivo_do_item`) em vez de exceção.

    ``bruto`` ``None`` sem motivo é processo que a fonte não devolveu.
    """
    with capturar_falha_do_item() as falha:
        return buscar(cnj), None
    logger.warning("%s: erro ao consultar %s: %s", tribunal, cnj, falha.exc)
    return None, falha.motivo


class _ComMotivo(Protocol):
    @property
    def motivo(self) -> str | None: ...


_Consulta = TypeVar("_Consulta", bound=_ComMotivo)
_Item = TypeVar("_Item")


@dataclass(frozen=True)
class LoteDeItens(Generic[_Item, _Consulta]):
    """O que muda entre os lotes de :func:`consultar_em_lote`: a consulta de um item e os ganchos do laço.

    Attributes:
        consultar: Consulta de um item. Não levanta para falha do item, que
            vem no ``motivo`` do resultado: uma exceção, inclusive de
            bloqueio, propaga e descarta o lote (com ``retomada``, os itens
            gravados ficam na pasta).
        falha: Resultado do item sem consulta, com o motivo: o que ``valido``
            recusa e o que o encerramento deixou para trás. Recebe o item
            como veio, para a linha e a tabela da pasta o levarem.
        sleep_time: Intervalo mínimo entre consultas, em segundos.
        encerrar: Recebe as consultas feitas até aqui e diz se o lote acaba.
        valido: Diz se o item pode ser consultado; sem ele, todos podem.
        tabela_do_item: A tabela do item com a consulta dele, a que o parse
            do raspador dá, ou as tabelas dele por nome, quando o método
            público devolve várias (o motivo sai da primeira,
            :meth:`~juscraper.utils.pagination.retomada.Retomada.gravar`);
            obrigatória com ``retomada``.
        motivo_na_pasta: O motivo que a pasta guarda para a consulta, quando
            não é o ``motivo`` dela: o da peça que falhou por motivo
            passageiro no processo baixado, que não vai para a tabela mas faz
            a retomada pedir o item de novo
            (:meth:`juscraper.core.pecas.ConsultaComPecas.motivo_na_pasta`). Sem ele, o
            ``motivo`` da consulta.
    """

    consultar: Callable[[_Item], _Consulta]
    falha: Callable[[_Item, str | None], _Consulta]
    _: KW_ONLY
    sleep_time: float
    encerrar: Callable[[list[_Consulta]], bool] | None = None
    valido: Callable[[_Item], bool] | None = None
    tabela_do_item: Callable[[_Item, _Consulta], pd.DataFrame | Mapping[str, pd.DataFrame]] | None = None
    motivo_na_pasta: Callable[[_Consulta], str | None] | None = None


def consultar_em_lote(
    cnjs: Collection[_Item],
    lote: LoteDeItens[_Item, _Consulta],
    *,
    retomada: Retomada | None = None,
) -> list[_Consulta]:
    """A consulta de cada CNJ, na ordem da entrada, até o lote ser encerrado: o laço de itens comum.

    O bloqueio anti-bot e o erro de disco valem para os itens seguintes: a
    consulta que sai com um motivo de :data:`MOTIVOS_QUE_ENCERRAM` encerra o
    lote. ``lote.encerrar`` acrescenta outra condição. No encerramento, cada CNJ seguinte recebe
    ``lote.falha(cnj, motivo)``, com o motivo da última consulta, sem novo pedido.
    Entre duas consultas, ``lote.sleep_time`` segundos do fim de uma ao começo da
    seguinte (:class:`~juscraper.core.intervalo.IntervaloEntrePedidos`): o
    processamento no meio, como a gravação na pasta, abate da espera. O
    item que ``lote.valido`` recusa (a célula vazia, o número fora da forma) sai
    ``lote.falha(item, MOTIVO_ENTRADA_INVALIDA)``, sem consulta nem espera. O
    laço chama ``falha`` na ordem da entrada, no lugar do item: quem monta
    a lista de falhas durante o laço (a da nota do 401) anota nela o item
    sem pedido.

    Com ``retomada`` (unidade ``item``), cada item vai para a pasta, na
    posição dele na entrada (1-based), como a tabela ``lote.tabela_do_item(item,
    consulta)`` e com o motivo da consulta. O item já gravado sem falha, ou
    com falha que repetir não muda (:data:`MOTIVOS_DEFINITIVOS`), não é
    consultado de novo, nem entra no retorno; o que falhou por motivo
    passageiro é pedido outra vez, e a gravação nova vale; o motivo que
    vale é o da coluna :data:`COLUNA_MOTIVO_FALHA` da tabela, se ela a tem,
    ou o de ``lote.motivo_na_pasta``. O item que o encerramento deixou sem consulta não vai para a pasta: o
    lote encerrado levanta ``ColetaParcialError`` com o que está nela (a
    causa é :class:`LoteEncerradoError`), e a retomada pede os que faltam.

    Args:
        cnjs: CNJs a consultar, em geral dentro de ``tqdm`` para a barra de
            progresso. Pode ser outro item, como as linhas de um DataFrame
            nos downloads em lote do eSAJ.
        lote: A consulta de um item e os ganchos do laço; ver :class:`LoteDeItens`.
        retomada: A pasta da coleta retomável (``baixar_com_retomada``).

    Raises:
        TypeError: ``retomada`` sem ``lote.tabela_do_item``.
        ColetaParcialError: Com ``retomada``, o lote encerrado com itens sem consulta.
    """
    tabela_do_item = lote.tabela_do_item
    if retomada is not None and tabela_do_item is None:
        raise TypeError("consultar_em_lote: a retomada exige 'tabela_do_item', a tabela que vai para a pasta.")
    pendentes = _itens_pendentes(cnjs, retomada)
    intervalo = IntervaloEntrePedidos()
    espera = partial(intervalo.pedido, lote.sleep_time) if lote.sleep_time else contextlib.nullcontext
    consultas: list[_Consulta] = []
    for posicao, cnj in pendentes:
        consulta = _consulta_do_item(cnj, lote, espera)
        consultas.append(consulta)
        parar = consulta.motivo in MOTIVOS_QUE_ENCERRAM or (lote.encerrar is not None and lote.encerrar(consultas))
        if retomada is not None and tabela_do_item is not None:
            tabela = tabela_do_item(cnj, consulta)
            motivo = consulta.motivo if lote.motivo_na_pasta is None else lote.motivo_na_pasta(consulta)
            retomada.gravar(posicao, tabela, None, motivo=_motivo_do_item(tabela, motivo))
        if parar:
            _completar_lote(consultas, pendentes, lote, retomada)
            break
    return consultas


def _consulta_do_item(
    item: _Item,
    lote: LoteDeItens[_Item, _Consulta],
    espera: Callable[[], contextlib.AbstractContextManager[object]],
) -> _Consulta:
    """A consulta do item, dentro da ``espera``; o que ``valido`` recusa sai ``falha(item, "entrada_invalida")``."""
    if lote.valido is not None and not lote.valido(item):
        return lote.falha(item, MOTIVO_ENTRADA_INVALIDA)
    with espera():
        return lote.consultar(item)


def _completar_lote(
    consultas: list[_Consulta],
    pendentes: Iterator[tuple[int, _Item]],
    lote: LoteDeItens[_Item, _Consulta],
    retomada: Retomada | None,
) -> None:
    """Preenche só os itens pendentes, sem pedido nem gravação na pasta, com o motivo da última consulta.

    O item que ``valido`` recusa sai ``entrada_invalida``: repetir a chamada não o muda.
    """
    motivo = consultas[-1].motivo
    logger.warning("O lote para (%s): os itens seguintes saem sem pedido.", motivo)
    feitas = len(consultas)
    consultas.extend(
        lote.falha(item, MOTIVO_ENTRADA_INVALIDA if lote.valido is not None and not lote.valido(item) else motivo)
        for _, item in pendentes
    )
    if retomada is not None and len(consultas) > feitas:
        retomada.levantar_parcial(LoteEncerradoError(motivo, len(consultas) - feitas))


class LoteEncerradoError(RuntimeError):
    """O lote retomável parou antes do fim (bloqueio anti-bot, ``encerrar``), com itens sem consulta.

    Com ``retomada``, sobe dentro do ``ColetaParcialError`` (``__cause__``):
    os itens sem consulta não vão para a pasta, e repetir a chamada os pede.
    """

    def __init__(self, motivo: str | None, sem_consulta: int) -> None:
        """Monta a mensagem com o motivo do encerramento e quantos itens ficaram sem consulta."""
        causa = f"em {motivo}" if motivo else "pelo critério de encerramento"
        super().__init__(f"o lote parou {causa}, e {sem_consulta} item(ns) ficaram sem consulta")
        self.motivo, self.sem_consulta = motivo, sem_consulta


def _motivo_do_item(tabelas: pd.DataFrame | Mapping[str, pd.DataFrame], motivo: str | None) -> str | None:
    """O motivo que a pasta guarda para o item: o primeiro da coluna de falha da tabela, se houver, ou o da consulta.

    O parse pode dar ao item um motivo que a consulta não tinha (o bruto
    recusado sai ``resposta_inesperada``), e é ele que diz se a retomada o
    pede de novo. O parse acrescenta motivo, não apaga: a tabela sem motivo
    fica com o da consulta, e o item volta a ser pedido. Do item com várias
    tabelas, vale a principal, a primeira.
    """
    tabela = next(iter(tabelas.values())) if isinstance(tabelas, Mapping) else tabelas
    if COLUNA_MOTIVO_FALHA not in tabela.columns:
        return motivo
    motivos = tabela[COLUNA_MOTIVO_FALHA].dropna()
    return str(motivos.iloc[0]) if len(motivos) else motivo


def _itens_pendentes(cnjs: Iterable[_Item], retomada: Retomada | None) -> Iterator[tuple[int, _Item]]:
    """Itens ainda sem consulta ou com falha passageira, na posição original."""
    gravados = {} if retomada is None else retomada.gravadas()
    for posicao, cnj in enumerate(cnjs, start=1):
        gravado = gravados.get(posicao)
        if gravado is None or (gravado.motivo is not None and gravado.motivo not in MOTIVOS_DEFINITIVOS):
            yield posicao, cnj


def linhas_de_processos(
    cnjs: list[str],
    brutos: Sequence[_Bruto | None],
    motivos: list[str | None],
    *,
    parse: Callable[[_Bruto], dict[str, Any]],
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    """Uma linha por CNJ, com ``id_cnj`` e :data:`COLUNA_MOTIVO_FALHA`.

    O bruto ``None`` vira linha só com ``id_cnj`` e o motivo do download. O
    bruto que ``parse`` recusa também, com o motivo de :func:`motivo_do_item`
    (em geral :data:`MOTIVO_RESPOSTA_INESPERADA`) quando o download não
    trouxe motivo, e o lote segue: o parse vem depois de todos os pedidos, e
    não há lote a encerrar. As colunas do detalhe que faltam entram depois,
    por :func:`linha_com_colunas`.
    """
    rows: list[dict[str, Any]] = []
    for cnj, bruto, motivo_download in zip(cnjs, brutos, motivos, strict=True):
        record: dict[str, Any] = {}
        motivo = motivo_download
        if bruto is not None:
            with capturar_falha_do_item() as falha:
                record = parse(bruto)
            if falha.falhou:
                logger.warning("Erro ao parsear detalhe de %s: %s", cnj, falha.exc)
                motivo = motivo or falha.motivo
        rows.append({**record, "id_cnj": cnj, COLUNA_MOTIVO_FALHA: motivo})
    return rows


def linha_com_colunas(linha: Mapping[str, Any], colunas: Iterable[str]) -> dict[str, Any]:
    """``linha`` com cada coluna de ``colunas`` que falta em ``None``, na ordem de ``colunas``.

    A linha não lida traz só a chave do processo (e o motivo); sem o
    preenchimento, um lote sem nenhuma linha lida sairia sem as colunas do
    detalhe (#442). As chaves de ``linha`` fora de ``colunas`` vêm depois.
    """
    return {**dict.fromkeys(colunas), **linha}


def falha_de_processo(processo: object, motivo: str) -> str:
    """A entrada do aviso e da nota do 401 para o processo que falhou: ``processo <rótulo>: <motivo>``.

    O processo sai por :func:`~juscraper.core.celula.rotulo_da_celula`: a
    célula vazia, ``(vazio)``.
    """
    return f"processo {rotulo_da_celula(processo)}: {motivo}"


def falhas_de_processos(linhas: pd.DataFrame | Sequence[Mapping[str, Any]], coluna: str) -> list[str]:
    """As entradas do aviso, uma por linha com motivo: o processo da ``coluna`` e o motivo.

    ``linhas`` é a tabela (a da pasta da retomada, a do laço do PDPJ) ou as
    linhas de um item, as do item sem pedido que entra na lista montada
    durante o laço (``anotar`` de :func:`~juscraper.core.lote.coletar_linhas_por_item`).
    """
    pares: Iterable[tuple[object, object]]
    if isinstance(linhas, Sequence):  # as linhas de um item; o DataFrame não é Sequence
        pares = ((linha.get(coluna), linha.get(COLUNA_MOTIVO_FALHA)) for linha in linhas)
    elif linhas.empty:
        return []
    else:
        pares = zip(linhas[coluna], linhas[COLUNA_MOTIVO_FALHA], strict=True)
    return [falha_de_processo(processo, motivo) for processo, motivo in pares if isinstance(motivo, str)]


def rotulo_do_documento(processo: object, documento: object) -> str:
    """O documento no aviso e na nota do 401: ``processo <rótulo>, documento <id>``.

    O processo e o documento saem por
    :func:`~juscraper.core.celula.rotulo_da_celula`. A entrada do documento
    consultado acrescenta o pedido que falhou (``, texto: <motivo>``); a do
    documento sem pedido ou lido da pasta da retomada, só o motivo
    (:func:`falhas_de_documentos`). O mesmo documento sai com o mesmo rótulo nas duas.
    """
    return f"processo {rotulo_da_celula(processo)}, documento {rotulo_da_celula(documento)}"


def falhas_de_documentos(
    linhas: pd.DataFrame | Sequence[Mapping[str, Any]],
    processo: Callable[[Mapping[str, Any]], object],
    documento: Callable[[Mapping[str, Any]], object],
) -> list[str]:
    """As entradas do aviso de ``download_documents``, uma por linha com motivo: ``<rótulo do documento>: <motivo>``.

    ``linhas`` é a tabela (a da pasta da retomada) ou as linhas de um item,
    as do processo sem pedido que entra na lista montada durante o laço
    (``anotar`` de :func:`~juscraper.core.lote.coletar_linhas_por_item`).
    ``processo`` e ``documento`` leem de cada linha o que vai em
    :func:`rotulo_do_documento`, como a entrada do documento consultado o
    escreve. A linha guarda um motivo por documento, e não o de cada
    conteúdo: a entrada sai sem o pedido que falhou.
    """
    if not isinstance(linhas, Sequence):  # a tabela; o DataFrame não é Sequence
        linhas = cast(list[dict[str, Any]], linhas.to_dict("records"))
    return [
        f"{rotulo_do_documento(processo(linha), documento(linha))}: {motivo}"
        for linha in linhas
        if isinstance(motivo := linha.get(COLUNA_MOTIVO_FALHA), str)
    ]


def avisar_falhas_de_processos(cnjs: list[str], motivos: list[str | None], metodo: str) -> None:
    """:func:`avisar_falhas` dos CNJs com motivo, como ``processo <cnj>: <motivo>`` (:func:`falha_de_processo`)."""
    falhas = [falha_de_processo(c, m) for c, m in zip(cnjs, motivos, strict=True) if m]
    avisar_falhas(falhas, metodo, "consulta(s) de processo")
