"""HTTP-level helpers for the TJMG second-degree case lookup (``cposg``).

A consulta processual de 2a instancia (``www4.tjmg.jus.br/juridico/sf``)
usa duas paginas:

1. ``proc_resultado2.jsp?listaProcessos=<numero>`` — aceita CNJ (20 digitos)
   ou numero TJMG (17 digitos) e lista todos os recursos daquele numero
   (dados resumidos + flag de segredo de justica). Aceita ate 20 numeros,
   separados por virgula, e mistura os recursos deles; quem os separa e
   :func:`~.cposg_parse.separar_por_numero`.
2. ``proc_partes_advogados2.jsp?listaProcessos=<numero TJMG>`` — partes e
   advogados (com OAB) de um recurso. So aceita o numero TJMG; com CNJ o
   backend responde HTTP 500. Um recurso por pedido: de varios, so vem o primeiro.

Em parte do dia, o portal pede o captcha numerico do TJMG antes da consulta: o
JavaScript pergunta a ``ValidacaoCaptchaAction.exibirCaptcha`` e, sem sessao
validada, as duas paginas respondem HTTP 401 (medido em 01/12/2026: 401 as
10h40, 200 sem captcha as 20h30, horario de Brasilia). O 401 leva a resolver o
captcha na mesma sessao e repetir a pagina (:mod:`.captcha`), como no ``cjsg``.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any, NamedTuple

from juscraper.common.celula import rotulo_da_celula
from juscraper.common.cnj import numero_de_processo_valido
from juscraper.common.sob_demanda import pd, requests
from juscraper.core.exceptions import CaptchaEsgotadoError, RetryExhaustedError
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_CAPTCHA_ESGOTADO,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVOS_DEFINITIVOS,
    MOTIVOS_QUE_ENCERRAM,
    avisar_falhas,
    capturar_falha_do_item,
    e_status,
    motivo_que_encerra,
    resposta_final,
)
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.consulta_em_lote import LoteDeItens, consultar_em_lote
from juscraper.utils.pagination.retomada import Retomada

from .captcha import STATUS_SESSAO_EXPIRADA, PortalCaptcha, exigir_captcha, repetir_revalidando
from .cposg_parse import cposg_parse, extract_partes_ids, format_numero_tjmg, motivo_do_resultado, separar_por_numero
from .schemas import DIGITOS_TJMG

logger = logging.getLogger("juscraper.tjmg")

BASE = "https://www4.tjmg.jus.br/juridico/sf"
RESULTADO_URL = f"{BASE}/proc_resultado2.jsp"
PARTES_URL = f"{BASE}/proc_partes_advogados2.jsp"

# O backend serve ISO-8859-1 sem declarar charset de forma confiavel.
ENCODING = "iso-8859-1"


SINAL_NAO_ENCONTRADO = "o portal diz nao ter o numero"
"""Sinal do ``nao_encontrado`` no aviso do ``cposg``.

É o aviso "Nenhum processo encontrado" do portal, lido por
:func:`~.cposg_parse.motivo_do_resultado`.
"""


PERFIL_CPOSG = "cposg"
"""Perfil HTTP das paginas de resultado e de partes do ``cposg`` e do captcha delas."""


def _corpo_dwr_cposg(code: str, _jsessionid: str) -> str:
    """Corpo DWR 3 da validacao do captcha; o DWR 3 recusa o corpo sem ``instanceId``."""
    return (
        "callCount=1\n"
        "nextReverseAjaxIndex=0\n"
        "c0-scriptName=ValidacaoCaptchaAction\n"
        "c0-methodName=isCaptchaValid\n"
        "c0-id=0\n"
        f"c0-param0=string:{code}\n"
        "batchId=0\n"
        "instanceId=0\n"
        "page=%2Fjuridico%2Fsf%2Fproc_massiva2.jsp\n"
        "scriptSessionId=\n"
        "windowName=\n"
    )


CAPTCHA_CPOSG = PortalCaptcha(BASE, _corpo_dwr_cposg, PERFIL_CPOSG)
"""Captcha da consulta de 2a instancia (``www4``), validado por DWR 3."""

NUMEROS_POR_PEDIDO = 20
"""O maximo do formulario de consulta em lote (``cMAX_PROCS``, em ``proc_massiva2.js``)."""

MAX_FALHAS_DE_CAPTCHA_SEGUIDAS = 3
"""Paginas seguidas com falha de captcha que param o lote, como o ``max_captcha_esgotado_seguidos`` do TRF6."""


SINAL_FORA_DO_AR = "Serviço Indisponível".encode(ENCODING)
"""O que a página do HTTP 500 traz quando a consulta está fora do ar (28/12/2026, 0h20 de Brasília).

Ela diz que os servidores "ficam indisponíveis diariamente dentro do período de 23:00 às 03:00".
"""


def _get(request_fn: RequestFn, url: str, numero: str) -> str:
    """GET de uma pagina da consulta, com o retry do perfil e a revalidacao do captcha no 401.

    Raises:
        CaptchaEsgotadoError: O portal recusou o captcha em todas as tentativas.
    """
    resp = repetir_revalidando(
        lambda: request_fn("GET", url, params={"listaProcessos": numero}, perfil=PERFIL_CPOSG),
        lambda: exigir_captcha(request_fn, CAPTCHA_CPOSG),
    )
    return resp.content.decode(ENCODING)


def _falha_de_captcha(exc: Exception) -> bool:
    """Se a falha e do captcha: recusado em todas as tentativas, ou HTTP 401 mesmo depois de aceito."""
    return isinstance(exc, CaptchaEsgotadoError) or e_status(exc, STATUS_SESSAO_EXPIRADA)


@dataclass(frozen=True)
class ConsultaDoTJMG:
    """O que muda entre os metodos que leem a consulta de 2a instancia: o ``cposg`` e o ``vinculos``."""

    nome: str
    digitos: tuple[int, ...]
    com_partes: bool
    tabela_do_item: Callable[[dict[str, Any]], pd.DataFrame]
    onde_saem_as_falhas: str


CONSULTA_CPOSG = ConsultaDoTJMG(
    nome="cposg",
    digitos=DIGITOS_TJMG,
    com_partes=True,
    tabela_do_item=lambda item: cposg_parse([item]),
    onde_saem_as_falhas=(
        f"Cada uma sai com o motivo em {COLUNA_MOTIVO_FALHA}: o numero numa linha so com id_cnj, a pagina "
        "de partes no recurso, com partes=None."
    ),
)


@dataclass
class _Lote:
    """Paginas de um lote do ``cposg`` ou do ``vinculos``, com a contagem das falhas de captcha seguidas.

    A validacao do captcha vale para a sessao inteira: falhas seguidas indicam
    pane geral (OCR errando sempre, corpo do DWR mudado, portal que ignora a
    validacao), e cada pagina seguinte pagaria uma rodada completa em vao (ate
    7 requisicoes). Com :data:`MAX_FALHAS_DE_CAPTCHA_SEGUIDAS` paginas seguidas
    assim, o lote para: as paginas seguintes saem ``captcha_esgotado``, sem
    requisicao.

    Para tambem na primeira pagina que esgota as tentativas com o portal fora
    do ar (:data:`SINAL_FORA_DO_AR`), o que acontece toda noite: insistir
    numero por numero so repetiria a recusa. Os seguintes saem com o motivo
    dela, que a ``retomada`` pede de novo.

    A pagina de resultado e pedida para ate :data:`NUMEROS_POR_PEDIDO` numeros
    de ``fila`` (os por consultar, sem repeticao, na ordem do laco) quando
    chega a vez do primeiro deles. O lote que falha, ou cujos recursos nao se
    ligam com certeza aos numeros, e refeito um por um.
    """

    request_fn: RequestFn
    sleep_time: float
    consulta: ConsultaDoTJMG = CONSULTA_CPOSG
    fila: list[str] = field(default_factory=list)
    lidos: dict[str, tuple[str | None, str | None]] = field(default_factory=dict)
    partes_lidas: dict[str, str] = field(default_factory=dict)
    falhas_de_captcha_seguidas: int = 0
    sem_consulta: int = 0
    motivo_fora_do_ar: str | None = None
    _resposta_fora_do_ar: bool = False
    intervalo: IntervaloEntrePedidos = field(default_factory=IntervaloEntrePedidos)

    def numero(self, numero: str) -> _Consulta:
        """O resultado de um numero e, se a consulta as le, as partes, como o item de :func:`cposg_download`.

        Cada pagina sai a ``sleep_time`` ou mais do fim da anterior do lote; a primeira, sem espera.
        O numero invalido da colecao nao chega aqui: o laco comum o recusa (:func:`baixar_numeros`).
        """
        partes: dict[str, str | None] = {}
        motivos_partes: dict[str, str | None] = {}
        resultado, motivo = self.resultado(numero)
        if resultado is not None:
            for n in extract_partes_ids(resultado) if self.consulta.com_partes else ():
                partes[n], motivos_partes[n] = self.partes(n)
        return _Consulta({
            "id_cnj": numero,
            "resultado": resultado,
            "partes": partes,
            "motivo_falha": motivo,
            "motivo_falha_partes": motivos_partes,
        })

    def resultado(self, numero: str) -> tuple[str | None, str | None]:
        """``(html, motivo)`` da pagina de resultado do numero: do lote dele ou, sem ela, de um pedido so seu."""
        if self.fila and self.fila[0] == numero:
            numeros, self.fila = self.fila[:NUMEROS_POR_PEDIDO], self.fila[NUMEROS_POR_PEDIDO:]
            if len(numeros) > 1 and not self.parou:
                self.lidos = self._pedir_juntos(numeros)
            self.partes_lidas = {}
        if numero in self.lidos:
            return self.lidos.pop(numero)
        html, motivo = self.pagina(RESULTADO_URL, numero)
        return html, motivo if html is None else motivo_do_resultado(html)

    def partes(self, numero_tjmg: str) -> tuple[str | None, str | None]:
        """A :meth:`pagina` de partes do recurso, pedida uma vez por lote: o agravo e o processo dele a dividem."""
        if numero_tjmg in self.partes_lidas:
            return self.partes_lidas[numero_tjmg], None
        html, motivo = self.pagina(PARTES_URL, numero_tjmg)
        if html is not None:
            self.partes_lidas[numero_tjmg] = html
        return html, motivo

    def _pedir_juntos(self, numeros: list[str]) -> dict[str, tuple[str | None, str | None]]:
        """O :meth:`resultado` de cada numero, num pedido so; vazio quando e preciso pedir um por um."""
        html, motivo = self.pagina(RESULTADO_URL, ",".join(numeros))
        if html is None:
            # O bloqueio e o portal fora do ar valem para todos, sem repetir o pedido.
            vale_para_todos = motivo in MOTIVOS_QUE_ENCERRAM or self.motivo_fora_do_ar is not None
            return dict.fromkeys(numeros, (None, motivo)) if vale_para_todos else {}
        paginas = separar_por_numero(html, numeros)
        if paginas is None:
            logger.warning(
                "TJMG %s: a resposta de %d numeros nao se liga a eles com certeza; consultando um por um.",
                self.consulta.nome,
                len(numeros),
            )
            return {}
        return {
            numero: (pagina, MOTIVO_NAO_ENCONTRADO if pagina is None else None) for numero, pagina in paginas.items()
        }

    def pagina(self, url: str, numero: str) -> tuple[str | None, str | None]:
        """``(html, None)`` da pagina, ou ``(None, motivo)`` quando a consulta falha ou o lote ja parou.

        A falha sai com o motivo de :func:`~juscraper.core.failures.motivo_do_item`,
        e o destino dela e o de :func:`~juscraper.core.failures.destino_da_falha`.
        Proprio daqui: o HTTP 401 e o captcha recusado depois de aceito, e o
        403/429 de um bloqueio de IP nao interrompe o lote, que so avisa no
        fim. A falha de captcha soma na contagem; qualquer outro resultado a
        zera, inclusive a falha de transporte da imagem do captcha ou da
        validacao DWR, que sai como a
        falha de transporte que e (o disjuntor e para o captcha que o portal
        recusa; o portal fora do ar ja cobra as tentativas do perfil
        ``"cposg"`` em cada pagina). A requisicao sai a ``sleep_time`` ou mais do fim da anterior
        do lote (:attr:`intervalo`).
        """
        if self.parou:
            self.sem_consulta += 1
            return None, self.motivo_fora_do_ar or MOTIVO_CAPTCHA_ESGOTADO
        with capturar_falha_do_item() as falha:
            with self.intervalo.pedido(self.sleep_time):
                # O portal pode sair do ar tambem na imagem ou na validacao do captcha.
                html = _get(partial(self.request_fn, on_response=self._ver_resposta), url, numero)
            self.falhas_de_captcha_seguidas = 0
            return html, None
        logger.warning("TJMG %s: falha ao consultar %s: %s", self.consulta.nome, numero, falha.exc)
        self.falhas_de_captcha_seguidas = self.falhas_de_captcha_seguidas + 1 if _falha_de_captcha(falha.exc) else 0
        if self._resposta_fora_do_ar and isinstance(falha.exc, RetryExhaustedError):
            self.motivo_fora_do_ar = falha.motivo
        return None, falha.motivo

    @property
    def parou(self) -> bool:
        """Se o lote parou, pelo captcha ou pelo portal fora do ar: as paginas seguintes saem sem pedido."""
        return self.motivo_fora_do_ar is not None or self.falhas_de_captcha_seguidas >= MAX_FALHAS_DE_CAPTCHA_SEGUIDAS

    def _ver_resposta(self, resposta: requests.Response) -> None:
        self._resposta_fora_do_ar = resposta.status_code >= 500 and SINAL_FORA_DO_AR in resposta.content

    @property
    def parada(self) -> str:
        """Por que o lote parou, para o aviso; vazio quando ele foi ate o fim."""
        if self.motivo_fora_do_ar is not None:
            frase = (
                "A consulta do TJMG esta fora do ar, o que o portal diz acontecer todo dia das 23h as 3h "
                "(horario de Brasilia), e o lote parou"
            )
            motivo = self.motivo_fora_do_ar
        elif self.sem_consulta:
            frase = (
                f"O captcha falhou em {MAX_FALHAS_DE_CAPTCHA_SEGUIDAS} paginas seguidas (recusado em todas as "
                "tentativas, ou HTTP 401 mesmo depois de aceito), e o lote parou"
            )
            motivo = MOTIVO_CAPTCHA_ESGOTADO
        else:
            return ""
        resto = f": {self.sem_consulta} pagina(s) ficaram sem consulta, com {motivo}" if self.sem_consulta else ""
        return f"{frase}{resto}."


class _Consulta(NamedTuple):
    """Um item de :func:`cposg_download`, com o motivo da pagina de resultado (o que o laco de itens le)."""

    item: dict[str, Any]

    @property
    def motivo(self) -> str | None:
        """O ``motivo_falha`` do item; sem ele, o bloqueio numa pagina de partes, para o lote encerrar nele."""
        motivo: str | None = self.item["motivo_falha"]
        return motivo or motivo_que_encerra(self.item["motivo_falha_partes"].values())


def _sem_pedido(numero: object, motivo: str | None) -> _Consulta:
    """O numero sem pedido, como veio, com o motivo: o que o laco recusa ou o que o encerramento deixou para tras.

    A parada do captcha e outra, do :class:`_Lote`.
    """
    return _Consulta({
        "id_cnj": numero,
        "resultado": None,
        "partes": {},
        "motivo_falha": motivo,
        "motivo_falha_partes": {},
    })


def _falha_do_numero(cnj: object, motivo: str) -> tuple[str, str]:
    """A falha da pagina de resultado de um numero, pelo ``id_cnj``, com e sem a pasta."""
    return f"processo {rotulo_da_celula(cnj)}", motivo


def _falha_das_partes(numero_tjmg: object, motivo: str) -> tuple[str, str]:
    """A falha da pagina de partes de um recurso, pelo numero TJMG formatado (``processo_interno``)."""
    return f"partes do recurso {numero_tjmg}", motivo


def falhas_da_tabela(tabela: pd.DataFrame) -> list[tuple[str, str]]:
    """As falhas ``(pagina, motivo)`` de :func:`avisar_falhas_do_lote` lidas da tabela da pasta de ``retomada``.

    A linha sem recurso e a do numero; a do recurso com motivo, a das partes
    dele. O recurso so tem motivo quando tem o link das partes, de onde sai o
    ``processo_interno``.
    """
    if tabela.empty:
        return []

    def coluna(nome: str) -> list[object]:
        return list(tabela[nome]) if nome in tabela.columns else [None] * len(tabela)

    return [
        _falha_das_partes(interno, motivo) if isinstance(processo, str) else _falha_do_numero(cnj, motivo)
        for cnj, processo, interno, motivo in zip(
            tabela["id_cnj"], coluna("processo"), coluna("processo_interno"), tabela[COLUNA_MOTIVO_FALHA], strict=True
        )
        if isinstance(motivo, str)
    ]


def avisar_falhas_do_lote(
    falhas: list[tuple[str, str]], parada: str, metodo: str, consulta: ConsultaDoTJMG = CONSULTA_CPOSG
) -> None:
    """Um ``UserWarning`` resumido com as falhas ``(pagina, motivo)``, aberto por ``metodo``.

    ``parada`` e a frase de :attr:`_Lote.parada`, vazia no lote que foi ate o fim.
    """
    motivos = {motivo for _, motivo in falhas}
    frases = [consulta.onde_saem_as_falhas]
    if parada:
        frases.append(parada)
    if motivos - MOTIVOS_DEFINITIVOS:
        frases.append(f"Rode o {consulta.nome} de novo mais tarde para os que falharam.")
    avisar_falhas(
        [f"{pagina}: {motivo}" for pagina, motivo in falhas],
        metodo,
        "consulta(s)",
        " ".join(frases),
        sinal_nao_encontrado=SINAL_NAO_ENCONTRADO,
    )


def cposg_download(
    numeros: list[str],
    request_fn: RequestFn,
    *,
    sleep_time: float = 1.0,
    metodo: str,
) -> list[dict]:
    """Baixa resultado e partes de cada número, no formato de :meth:`TJMGScraper.cposg_download`.

    A falha de uma página deixa o número, ou o recurso, sem dados, e o lote
    segue; com o captcha falhando em :data:`MAX_FALHAS_DE_CAPTCHA_SEGUIDAS`
    páginas seguidas, ou o portal fora do ar, o lote para (:class:`_Lote`). Um
    único ``UserWarning`` no fim, aberto por ``metodo``, resume as falhas.
    """
    out, parada = baixar_numeros(numeros, request_fn, sleep_time=sleep_time)
    falhas: list[tuple[str, str]] = []
    for item in out:
        if item["motivo_falha"]:
            falhas.append(_falha_do_numero(item["id_cnj"], item["motivo_falha"]))
        falhas += [_falha_das_partes(format_numero_tjmg(n), m) for n, m in item["motivo_falha_partes"].items() if m]
    avisar_falhas_do_lote(falhas, parada, metodo)
    return out


def baixar_numeros(
    numeros: list[str],
    request_fn: RequestFn,
    *,
    sleep_time: float,
    retomada: Retomada | None = None,
    consulta: ConsultaDoTJMG = CONSULTA_CPOSG,
) -> tuple[list[dict], str]:
    """Os itens de :func:`cposg_download`, sem o aviso, e por que o lote parou (:attr:`_Lote.parada`).

    O laco e o de itens comum (:func:`~juscraper.utils.consulta_em_lote.consultar_em_lote`).
    Com ``retomada``, cada numero vai para a pasta como
    ``consulta.tabela_do_item(item)`` (unidade ``item``), e o retorno traz so os
    numeros consultados nesta sessao. O numero invalido da colecao
    (``consulta.digitos``) sai ``entrada_invalida`` no laco, sem
    pedido nem espera.
    """
    valido = partial(numero_de_processo_valido, digitos=consulta.digitos)
    gravadas = {} if retomada is None else retomada.gravadas()
    prontos = {posicao for posicao, gravada in gravadas.items() if resposta_final(gravada.motivo)}
    por_consultar = (n for posicao, n in enumerate(numeros, start=1) if posicao not in prontos and valido(n))
    lote = _Lote(request_fn, sleep_time, consulta, list(dict.fromkeys(por_consultar)))
    consultas = consultar_em_lote(
        numeros,
        LoteDeItens(
            lote.numero,
            _sem_pedido,
            sleep_time=0,  # o intervalo e por pagina, no _Lote
            tabela_do_item=lambda _numero, feita: consulta.tabela_do_item(feita.item),
            valido=valido,
        ),
        retomada=retomada,
        descricao=f"TJMG {consulta.nome}",
    )
    return [feita.item for feita in consultas], lote.parada
