"""Motivo de falha por linha, em vocabulário fechado, e a matriz de falhas.

Scrapers que devolvem uma linha por item mesmo quando a requisição do item
falha registram o motivo em :data:`COLUNA_MOTIVO_FALHA`. Vocabulário em
:data:`MOTIVOS_FALHA`; motivo de uma exceção em
:func:`motivo_falha_ou_inesperada`; destino num laço em
:func:`destino_da_falha`; se repetir resolve em :func:`repetir_resolve`.
Tabela de casos em ``tests/test_matriz_de_falhas.py`` (``TABELA_DA_MATRIZ``).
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
from tqdm import tqdm

if TYPE_CHECKING:
    import pandas as pd

from juscraper.common.avisos import avisar
from juscraper.common.celula import rotulo_da_celula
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
"""Coluna do motivo de falha nos DataFrames com uma linha por item; ``None`` na linha sem falha."""

MOTIVO_NAO_ENCONTRADO = "nao_encontrado"
"""Processo que a fonte declara ausente, por um sinal dela que o scraper passa a :func:`avisar_falhas`.

É motivo, e não resposta ``None``: uma lista de documentos vazia se
confundiria com processo sem peças.
"""

MOTIVO_SEM_ACORDAO = "sem_acordao"
"""Processo encontrado, mas sem acórdão acessível na data pedida (inteiro teor pela movimentação do eSAJ)."""

MOTIVO_NAO_PDF = "nao_pdf"
"""O servidor respondeu ao pedido de PDF com outra coisa; nada foi gravado."""

MOTIVO_RESPOSTA_INESPERADA = "resposta_inesperada"
"""Página fora do formato (:class:`~juscraper.core.exceptions.PaginaInesperadaError`) ou erro sem motivo próprio.

O erro sem motivo no vocabulário sai com este (:func:`motivo_falha_ou_inesperada`),
para que a linha siga no lote em vez de derrubá-lo.
"""

MOTIVO_ENTRADA_INVALIDA = "entrada_invalida"
"""A linha de entrada não traz um valor utilizável (número CNJ, data); nada foi pedido à fonte."""

MOTIVO_BLOQUEIO_ANTI_BOT = "bloqueio_anti_bot"
"""Um bot manager (Akamai, CloudFront, AWS WAF, F5) desafiou ou bloqueou (:class:`BotChallengeBlockedError`).

Encerra o lote (:data:`MOTIVOS_QUE_ENCERRAM`). Aguardar alguns minutos ou
trocar de IP antes de pedir de novo só as linhas que falharam.
"""

MOTIVO_CAPTCHA_ESGOTADO = "captcha_esgotado"
"""O portal recusou o captcha resolvido em todas as tentativas (:class:`CaptchaEsgotadoError`).

Depois de várias seguidas, o scraper pode encerrar o lote, e as linhas seguintes saem com este motivo.
"""

MOTIVO_LIMITE_DE_REQUISICOES = "limite_de_requisicoes"
"""O serviço recusou o pedido por excesso de requisições, sem status retentável (o TSE, em HTTP 200 com texto).

Basta esperar e pedir de novo só as linhas que falharam.
"""

MOTIVO_ERRO_DE_GRAVACAO = "erro_de_gravacao"
"""O arquivo foi baixado, mas gravá-lo falhou (:class:`~juscraper.core.download.ErroDeGravacaoError`).

Encerra o lote (:data:`MOTIVOS_QUE_ENCERRAM`): os CNJs seguintes saem com o
mesmo motivo, sem pedido.
"""

MOTIVO_RESPOSTA_PARCIAL = "resposta_parcial"
"""A fonte declara a resposta incompleta (o DataJud com shard falho ou ``timed_out``); repetir pode completá-la."""

MOTIVO_COMPRESSAO_NAO_SUPORTADA = "compressao_nao_suportada"
"""Compressão que a instalação não descomprime (:class:`~juscraper.core.http.CompressaoNaoSuportadaError`).

``br`` sem o brotli, por exemplo. Instalar o pacote que a mensagem indica e
pedir de novo só as linhas que falharam.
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
"""Valores possíveis de :data:`COLUNA_MOTIVO_FALHA`; ``<status>`` é o código HTTP.

Cada ``MOTIVO_*`` se explica na própria constante. Os demais saem de :func:`motivo_falha`:

- ``http_<status>``: a resposta veio com esse status;
- ``retry_esgotado_<status>``: status retentável até o fim das tentativas;
- ``timeout``: leitura lenta; o ``timeout`` do perfil pode estar curto;
- ``conexao``: host inalcançável, ou conexão que cai no meio do corpo;
- ``json_invalido``: corpo que não é JSON, ou JSON na forma errada.
"""

MOTIVOS_DEFINITIVOS: frozenset[str] = frozenset({MOTIVO_NAO_ENCONTRADO, MOTIVO_SEM_ACORDAO, MOTIVO_ENTRADA_INVALIDA})
"""Motivos que repetir a consulta não muda: a retomada não pede de novo o item gravado com um deles."""

STATUS_TOKEN_INVALIDO = 401
"""Status da credencial de quem usa recusada, que interrompe o lote em vez de virar linha de falha.

Só nos raspadores com ``HTTPScraper.credencial_de_quem_usa`` (DataJud, PDPJ,
JusBR), onde sai :class:`~juscraper.core.exceptions.CredencialRecusadaError`;
nos demais, é a sessão do portal e vira a linha do item. O 403 fica de fora:
a PDPJ pode negar um documento só (um sigiloso) com token válido.
"""

STATUS_CONSULTA_FALHA = "Falha na consulta"
"""Valor de ``status_consulta`` da linha cuja requisição falhou, no ``cpopg`` e nos scrapers da PDPJ."""

EXEMPLOS_NO_AVISO = 3
"""Quantas falhas o aviso agregado e a nota do 401 citam; as demais entram só na contagem."""


class ErroComMotivo(Exception):
    """Base das exceções com motivo de falha próprio, no atributo de classe ``motivo``.

    A subclasse herda esta base junto com a que já tem (``OSError``,
    ``ValueError``) e define o seu ``motivo``, um valor de :data:`MOTIVOS_FALHA`;
    sem ``motivo`` próprio, sai :data:`MOTIVO_RESPOSTA_INESPERADA`.
    """

    motivo: ClassVar[str] = MOTIVO_RESPOSTA_INESPERADA


class EntradaInvalidaError(ValueError, ErroComMotivo):
    """Base de "o valor da linha de entrada não serve para o pedido"; nada é pedido à fonte.

    ``except`` com esta base pega a subclasse de cada raspador (``CodigoInvalidoError``
    do TSE, ``EnderecoInvalidoError`` do STM).
    """

    motivo = MOTIVO_ENTRADA_INVALIDA


class ErroQueEncerra(ErroComMotivo):
    """Base da :class:`ErroComMotivo` que vale também para os itens seguintes: :data:`Destino.ENCERRA`.

    Com ``encerra_o_lote`` (o padrão), o ``motivo`` tem de estar em
    :data:`MOTIVOS_QUE_ENCERRAM`; a que encerra só o laço de dentro
    (:class:`~juscraper.core.pecas.PecasEncerradasError`) o desliga.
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

    Ambiente, autenticação, pasta recusada, coleta parcial e interrupção propagam;
    bloqueio anti-bot e :class:`ErroQueEncerra` encerram o laço; as demais viram linha.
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
    """Diz se :func:`destino_da_falha` manda ``exc`` virar linha (:data:`Destino.LINHA`): perde só o item."""
    return destino_da_falha(exc) is Destino.LINHA


def repetir_resolve(exc: BaseException) -> bool:
    """Diz se repetir a chamada pode dar outro resultado para a falha ``exc``: o eixo (b) da matriz de falhas.

    Não resolve a falha que propaga, salvo a interrupção manual e a falha de
    autenticação ``passageira`` (o SSO do PJe fora do ar), nem a de motivo
    em :data:`MOTIVOS_DEFINITIVOS`. Decide a coleta parcial da retomada e o
    ``ColetaParcialError`` do laço de páginas.
    """
    if not isinstance(exc, Exception):
        return True
    destino = destino_da_falha(exc)
    if destino is Destino.PROPAGA:
        return isinstance(exc, FalhaDeAutenticacaoError) and exc.passageira
    return destino is Destino.ENCERRA or motivo_falha_ou_inesperada(exc) not in MOTIVOS_DEFINITIVOS


MOTIVOS_QUE_ENCERRAM: frozenset[str] = frozenset({MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_ERRO_DE_GRAVACAO})
"""Os motivos do item que encerram o lote em :func:`consultar_em_lote`: os das falhas que valem para os itens seguintes.

São os das exceções de :data:`Destino.ENCERRA` (bloqueio anti-bot e cada
:class:`ErroQueEncerra` com ``encerra_o_lote``). Encerra também o item que chega
ao lote só com o motivo, porque a falha virou linha mais dentro.
"""


def motivo_que_encerra(motivos: Iterable[str | None]) -> str | None:
    """O primeiro de ``motivos`` em :data:`MOTIVOS_QUE_ENCERRAM`; ``None`` sem nenhum."""
    return next((motivo for motivo in motivos if motivo in MOTIVOS_QUE_ENCERRAM), None)


def motivo_de_varios_pedidos(*motivos: str | None) -> str | None:
    """O motivo da linha feita de vários pedidos: o que encerra o lote, se algum encerra; senão, o primeiro."""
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
    """Traduz a exceção de uma requisição no motivo de falha da linha, um valor de :data:`MOTIVOS_FALHA`.

    ``requests.ConnectTimeout`` sai ``conexao``: o teste de conexão vem antes.

    Raises:
        TypeError: Exceção fora do vocabulário, ou sem status HTTP onde ele é exigido.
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

    É o único lugar que escolhe o motivo pela exceção: o ``motivo`` da
    :class:`ErroComMotivo`, :data:`MOTIVO_CAPTCHA_ESGOTADO` ou o de
    :func:`motivo_falha`. O destino da falha é de :func:`destino_da_falha`.
    """
    if isinstance(exc, ErroComMotivo):
        return exc.motivo
    if isinstance(exc, CaptchaEsgotadoError):
        return MOTIVO_CAPTCHA_ESGOTADO
    with contextlib.suppress(TypeError):
        return motivo_falha(exc)
    return MOTIVO_RESPOSTA_INESPERADA


def motivo_do_item(exc: BaseException) -> str:
    """O motivo da falha ``exc`` de um item no laço de itens; levanta ``exc`` quando :func:`falha_propaga`."""
    if falha_propaga(exc):
        raise exc
    return motivo_falha_ou_inesperada(exc)


class FalhaDoItem:
    """O ``except`` de cada item do laço, num lugar só: a falha vira ``falha.motivo`` e o laço segue.

    Use por :func:`capturar_falha_do_item`. A falha que propaga
    (:func:`falha_propaga`) sobe como veio. O código depois do ``with`` só
    roda quando o bloco falhou.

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
    """Diz se ``exc`` é o ``HTTPError`` de um dos ``status``, como ``e_status(exc, *RETRYABLE_STATUSES)``."""
    return status_http(exc) in status


def e_token_invalido(exc: BaseException) -> TypeGuard[CredencialRecusadaError]:
    """Diz se ``exc`` é o 401 da credencial de quem usa (ver :data:`STATUS_TOKEN_INVALIDO`)."""
    return isinstance(exc, CredencialRecusadaError)


def notas_do_erro(exc: BaseException) -> list[str]:
    """As notas (``__notes__``) de ``exc``, cada uma como ``str``; lista vazia sem notas."""
    notas = getattr(exc, "__notes__", None)
    return [str(nota) for nota in notas] if isinstance(notas, list | tuple) else []


def descrever_erro(exc: BaseException) -> str:
    """O ``repr`` de ``exc`` seguido das notas dele, para embutir o erro original no meio de uma frase.

    ``{exc!r}`` não mostra as notas, que trazem a pasta com os arquivos baixados
    ou as falhas anteriores ao 401. Sai sem o ponto final, e com a barra
    invertida que o ``repr`` dobra desdobrada (o caminho do Windows).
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

    Aponta para quem chamou o método público (:func:`juscraper.common.avisos.avisar`);
    com alguma falha ``bloqueio_anti_bot``, sai :class:`BloqueioAntiBotWarning`.

    Args:
        falhas: Ver :func:`resumir_falhas`. Lista vazia não emite aviso.
        metodo: Nome qualificado do método público, que abre a mensagem.
        descricao: Ver :func:`resumir_falhas`.
        consequencia: Frase que fecha o aviso, dizendo onde a falha aparece no resultado.
        sinal_nao_encontrado: O sinal da fonte que dá :data:`MOTIVO_NAO_ENCONTRADO`,
            sem ponto final; com alguma entrada nesse motivo, entra
            ``"nao_encontrado: <sinal>."`` antes de ``consequencia``.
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

    Nota (``__notes__``), e não ``warnings.warn``: com ``-W error``, o aviso
    trocaria o erro e esconderia a causa real. ``<interrupcao>`` é o atributo
    de classe do erro ("do 401", "da falha do SSO").

    Args:
        erro: O erro que interrompeu o lote e sobe.
        falhas: Ver :func:`resumir_falhas`. Lista vazia não anota.
        descricao: Ver :func:`resumir_falhas`.
    """
    if falhas:
        erro.add_note(f"Antes {erro.interrupcao}, {resumir_falhas(falhas, descricao)}")


@contextlib.contextmanager
def anotando_falhas_anteriores(falhas: list[str], descricao: str) -> Iterator[None]:
    """Deixa subir a falha de autenticação que interrompe o lote, com as ``falhas`` anteriores numa nota.

    O 401 da credencial e a falha do SSO ao renovar o token propagam em todo
    laço; a nota é a de :func:`anotar_falhas_anteriores`, com as ``falhas``
    como estão no momento do erro.
    """
    try:
        yield
    except FalhaDeAutenticacaoError as erro:
        anotar_falhas_anteriores(erro, falhas, descricao)
        raise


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
        consultar: Consulta de um item. A falha do item vem no ``motivo`` do
            resultado; uma exceção propaga e descarta o lote.
        falha: Resultado do item sem consulta, com o motivo: o que ``valido``
            recusa e o que o encerramento deixou para trás.
        sleep_time: Intervalo mínimo, em segundos, do fim de uma consulta ao começo da seguinte.
        encerrar: Recebe as consultas feitas até aqui e diz se o lote acaba.
        valido: Diz se o item pode ser consultado; sem ele, todos podem.
        tabela_do_item: A tabela do item, ou as tabelas por nome (o motivo sai
            da primeira); obrigatória com ``retomada``.
        motivo_na_pasta: O motivo que a pasta guarda, quando não é o ``motivo``
            da consulta (:meth:`juscraper.core.pecas.ConsultaComPecas.motivo_na_pasta`).
    """

    consultar: Callable[[_Item], _Consulta]
    falha: Callable[[_Item, str | None], _Consulta]
    _: KW_ONLY
    sleep_time: float
    encerrar: Callable[[list[_Consulta]], bool] | None = None
    valido: Callable[[_Item], bool] | None = None
    tabela_do_item: Callable[[_Item, _Consulta], pd.DataFrame | Mapping[str, pd.DataFrame]] | None = None
    motivo_na_pasta: Callable[[_Consulta], str | None] | None = None


class _ItemGravado(Protocol):
    """Unidade já gravada numa coleta retomável, com o motivo da última tentativa."""

    @property
    def motivo(self) -> str | None:
        """Motivo da falha registrada, ou ``None`` quando o item foi concluído."""


class RetomadaDoLote(Protocol):
    """Contrato estrutural da retomada usado por :func:`consultar_em_lote`."""

    def gravadas(self) -> Mapping[int, _ItemGravado]:
        """Unidades já gravadas, indexadas pela posição 1-based."""

    def gravar_falha(
        self,
        pagina: int,
        tabela: pd.DataFrame | Mapping[str, pd.DataFrame],
        motivo: str | None,
    ) -> None:
        """Grava o resultado da unidade com o motivo de falha."""

    def levantar_parcial(self, exc: Exception) -> None:
        """Levanta :class:`ColetaParcialError` com o que já está na pasta."""


def consultar_em_lote(
    cnjs: Collection[_Item],
    lote: LoteDeItens[_Item, _Consulta],
    *,
    retomada: RetomadaDoLote | None = None,
    descricao: str | None = None,
) -> list[_Consulta]:
    """A consulta de cada CNJ, na ordem da entrada, até o lote ser encerrado: o laço de itens comum.

    A consulta com motivo de :data:`MOTIVOS_QUE_ENCERRAM`, ou ``lote.encerrar``
    verdadeiro, encerra o lote: cada item seguinte recebe ``lote.falha(item, motivo)``
    com o motivo da última consulta, sem pedido. O item que ``lote.valido``
    recusa sai ``lote.falha(item, MOTIVO_ENTRADA_INVALIDA)``, sem consulta nem
    espera. ``falha`` é chamada na ordem da entrada, no lugar do item.

    Com ``retomada``, cada item vai para a pasta na posição dele (1-based); o já
    gravado sem falha ou com motivo de :data:`MOTIVOS_DEFINITIVOS` não é pedido
    de novo nem entra no retorno. O lote encerrado com itens sem consulta levanta
    ``ColetaParcialError`` (causa :class:`LoteEncerradoError`).

    Args:
        cnjs: Itens a consultar (CNJs ou linhas de um DataFrame).
        lote: A consulta de um item e os ganchos do laço; ver :class:`LoteDeItens`.
        retomada: A pasta da coleta retomável (``baixar_com_retomada``).
        descricao: O texto da barra de progresso; sem ele, não há barra. A barra se fecha na saída, também
            quando uma falha sobe (ver ``tests/test_barras_de_progresso.py``).

    Raises:
        TypeError: ``retomada`` sem ``lote.tabela_do_item``.
        ColetaParcialError: Com ``retomada``, o lote encerrado com itens sem consulta.
    """
    tabela_do_item = lote.tabela_do_item
    if retomada is not None and tabela_do_item is None:
        raise TypeError("consultar_em_lote: a retomada exige 'tabela_do_item', a tabela que vai para a pasta.")
    intervalo = IntervaloEntrePedidos()
    espera = partial(intervalo.pedido, lote.sleep_time) if lote.sleep_time else contextlib.nullcontext
    consultas: list[_Consulta] = []
    with tqdm(cnjs, desc=descricao, disable=descricao is None) as barra:
        pendentes = _itens_pendentes(barra, retomada)
        for posicao, cnj in pendentes:
            consulta = _consulta_do_item(cnj, lote, espera)
            consultas.append(consulta)
            parar = consulta.motivo in MOTIVOS_QUE_ENCERRAM or (lote.encerrar is not None and lote.encerrar(consultas))
            if retomada is not None and tabela_do_item is not None:
                tabela = tabela_do_item(cnj, consulta)
                motivo = consulta.motivo if lote.motivo_na_pasta is None else lote.motivo_na_pasta(consulta)
                retomada.gravar_falha(posicao, tabela, _motivo_do_item(tabela, motivo))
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
    retomada: RetomadaDoLote | None,
) -> None:
    """Preenche os itens pendentes com o motivo da última consulta (ou ``entrada_invalida``), sem pedido."""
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
    """O lote retomável parou antes do fim, com itens sem consulta: a ``__cause__`` do ``ColetaParcialError``."""

    def __init__(self, motivo: str | None, sem_consulta: int) -> None:
        """Monta a mensagem com o motivo do encerramento e quantos itens ficaram sem consulta."""
        causa = f"em {motivo}" if motivo else "pelo critério de encerramento"
        super().__init__(f"o lote parou {causa}, e {sem_consulta} item(ns) ficaram sem consulta")
        self.motivo, self.sem_consulta = motivo, sem_consulta


def _motivo_do_item(tabelas: pd.DataFrame | Mapping[str, pd.DataFrame], motivo: str | None) -> str | None:
    """O motivo que a pasta guarda para o item: o primeiro da coluna de falha da tabela, se houver, ou o da consulta.

    O parse acrescenta motivo, não apaga. Do item com várias tabelas, vale a primeira.
    """
    tabela = next(iter(tabelas.values())) if isinstance(tabelas, Mapping) else tabelas
    if COLUNA_MOTIVO_FALHA not in tabela.columns:
        return motivo
    motivos = tabela[COLUNA_MOTIVO_FALHA].dropna()
    return str(motivos.iloc[0]) if len(motivos) else motivo


def _itens_pendentes(cnjs: Iterable[_Item], retomada: RetomadaDoLote | None) -> Iterator[tuple[int, _Item]]:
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

    O bruto ``None``, ou que ``parse`` recusa, vira linha só com ``id_cnj`` e o
    motivo (o do download ou o de :func:`motivo_do_item`); o lote segue.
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
    """``linha`` com cada coluna de ``colunas`` que falta em ``None``, na ordem de ``colunas``; as outras depois."""
    return {**dict.fromkeys(colunas), **linha}


def falha_de_processo(processo: object, motivo: str) -> str:
    """A entrada do aviso e da nota do 401 para o processo que falhou: ``processo <rótulo>: <motivo>``."""
    return f"processo {rotulo_da_celula(processo)}: {motivo}"


def falhas_de_processos(linhas: pd.DataFrame | Sequence[Mapping[str, Any]], coluna: str) -> list[str]:
    """As entradas do aviso, uma por linha com motivo (:func:`falha_de_processo`); ``linhas``, tabela ou lista."""
    pares: Iterable[tuple[object, object]]
    if isinstance(linhas, Sequence):  # as linhas de um item; o DataFrame não é Sequence
        pares = ((linha.get(coluna), linha.get(COLUNA_MOTIVO_FALHA)) for linha in linhas)
    elif linhas.empty:
        return []
    else:
        pares = zip(linhas[coluna], linhas[COLUNA_MOTIVO_FALHA], strict=True)
    return [falha_de_processo(processo, motivo) for processo, motivo in pares if isinstance(motivo, str)]


def rotulo_do_documento(processo: object, documento: object) -> str:
    """O documento no aviso e na nota do 401: ``processo <rótulo>, documento <id>``."""
    return f"processo {rotulo_da_celula(processo)}, documento {rotulo_da_celula(documento)}"


def falhas_de_documentos(
    linhas: pd.DataFrame | Sequence[Mapping[str, Any]],
    processo: Callable[[Mapping[str, Any]], object],
    documento: Callable[[Mapping[str, Any]], object],
) -> list[str]:
    """As entradas do aviso de ``download_documents``, uma por linha com motivo: ``<rótulo do documento>: <motivo>``.

    ``linhas`` é a tabela ou a lista de linhas; ``processo`` e ``documento`` leem
    de cada linha o que vai em :func:`rotulo_do_documento`. A entrada sai sem o
    pedido que falhou.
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
