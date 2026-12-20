"""HTTP-level helpers for the TJMG second-degree case lookup (``cposg``).

A consulta processual de 2a instancia (``www4.tjmg.jus.br/juridico/sf``)
usa duas paginas:

1. ``proc_resultado2.jsp?listaProcessos=<numero>`` — aceita CNJ (20 digitos)
   ou numero TJMG (17 digitos) e lista todos os recursos daquele numero
   (dados resumidos + flag de segredo de justica).
2. ``proc_partes_advogados2.jsp?listaProcessos=<numero TJMG>`` — partes e
   advogados (com OAB) de um recurso. So aceita o numero TJMG; com CNJ o
   backend responde HTTP 500.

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
from typing import Any, NamedTuple

import pandas as pd
from tqdm.auto import tqdm

from juscraper.core.celula import rotulo_da_celula
from juscraper.core.exceptions import CaptchaEsgotadoError
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_CAPTCHA_ESGOTADO,
    MOTIVOS_DEFINITIVOS,
    avisar_falhas,
    consultar_em_lote,
    e_status,
    motivo_do_item,
    motivo_que_encerra,
)
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.cnj import numero_de_processo_valido
from juscraper.utils.pagination.retomada import Retomada

from .captcha import STATUS_SESSAO_EXPIRADA, PortalCaptcha, exigir_captcha, repetir_revalidando
from .cposg_parse import extract_partes_ids, motivo_do_resultado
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

MAX_FALHAS_DE_CAPTCHA_SEGUIDAS = 3
"""Paginas seguidas com falha de captcha que param o lote, como o ``max_captcha_esgotado_seguidos`` do TRF6."""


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


@dataclass
class _Lote:
    """Paginas de um lote do ``cposg``, com a contagem das falhas de captcha seguidas.

    A validacao do captcha vale para a sessao inteira: falhas seguidas indicam
    pane geral (OCR errando sempre, corpo do DWR mudado, portal que ignora a
    validacao), e cada pagina seguinte pagaria uma rodada completa em vao (ate
    7 requisicoes). Com :data:`MAX_FALHAS_DE_CAPTCHA_SEGUIDAS` paginas seguidas
    assim, o lote para: as paginas seguintes saem ``captcha_esgotado``, sem
    requisicao.
    """

    request_fn: RequestFn
    sleep_time: float
    falhas_de_captcha_seguidas: int = 0
    sem_consulta: int = 0
    intervalo: IntervaloEntrePedidos = field(default_factory=IntervaloEntrePedidos)

    def numero(self, numero: str) -> _Consulta:
        """O resultado e as partes de um numero, como o item de :func:`cposg_download`.

        Cada pagina sai a ``sleep_time`` ou mais do fim da anterior do lote; a primeira, sem espera.
        O numero invalido da colecao nao chega aqui: o laco comum o recusa (:func:`_numero_valido`).
        """
        partes: dict[str, str | None] = {}
        motivos_partes: dict[str, str | None] = {}
        resultado, motivo = self.pagina(RESULTADO_URL, numero)
        if resultado is not None:
            motivo = motivo_do_resultado(resultado)
            for n in extract_partes_ids(resultado):
                partes[n], motivos_partes[n] = self.pagina(PARTES_URL, n)
        return _Consulta({
            "id_cnj": numero,
            "resultado": resultado,
            "partes": partes,
            "motivo_falha": motivo,
            "motivo_falha_partes": motivos_partes,
        })

    def pagina(self, url: str, numero: str) -> tuple[str | None, str | None]:
        """``(html, None)`` da pagina, ou ``(None, motivo)`` quando a consulta falha ou o lote ja parou.

        A falha sai com o motivo de :func:`~juscraper.core.failures.motivo_do_item`,
        e o destino dela e o de :func:`~juscraper.core.failures.destino_da_falha`.
        Proprio daqui: o HTTP 401 e o captcha recusado depois de aceito, e o
        403/429 de um bloqueio de IP nao interrompe o lote, que so avisa no
        fim. A falha de captcha soma na contagem; qualquer outro resultado a
        zera, inclusive a falha de transporte da imagem do captcha ou da
        validacao DWR, que sai como a
        falha de transporte que e (``docs/_dev/tjmg.md`` > **Consulta cposg do
        TJMG**). A requisicao sai a ``sleep_time`` ou mais do fim da anterior
        do lote (:attr:`intervalo`).
        """
        if self.falhas_de_captcha_seguidas >= MAX_FALHAS_DE_CAPTCHA_SEGUIDAS:
            self.sem_consulta += 1
            return None, MOTIVO_CAPTCHA_ESGOTADO
        try:
            with self.intervalo.pedido(self.sleep_time):
                html = _get(self.request_fn, url, numero)
        except Exception as exc:  # noqa: BLE001 - motivo_do_item levanta a falha que propaga
            motivo = motivo_do_item(exc)
            logger.warning("TJMG cposg: falha ao consultar %s: %s", numero, exc)
            self.falhas_de_captcha_seguidas = self.falhas_de_captcha_seguidas + 1 if _falha_de_captcha(exc) else 0
            return None, motivo
        self.falhas_de_captcha_seguidas = 0
        return html, None


class _Consulta(NamedTuple):
    """Um item de :func:`cposg_download`, com o motivo da pagina de resultado (o que o laco de itens le)."""

    item: dict[str, Any]

    @property
    def motivo(self) -> str | None:
        """O ``motivo_falha`` do item; sem ele, o bloqueio numa pagina de partes, para o lote encerrar nele."""
        motivo: str | None = self.item["motivo_falha"]
        return motivo or motivo_que_encerra(self.item["motivo_falha_partes"].values())


def _numero_valido(numero: object) -> bool:
    """O ``valido=`` do laco: 17 ou 20 digitos (:data:`~.schemas.DIGITOS_TJMG`)."""
    return numero_de_processo_valido(numero, DIGITOS_TJMG)


def _sem_pedido(motivo: str | None) -> _Consulta:
    """O numero sem pedido, com o motivo: o que o laco recusa ou o que o encerramento do lote deixou para tras.

    O laco de itens nao passa o numero: :func:`baixar_numeros` o preenche
    pela posicao. A parada do captcha e outra, do :class:`_Lote`.
    """
    return _Consulta({
        "id_cnj": None,
        "resultado": None,
        "partes": {},
        "motivo_falha": motivo,
        "motivo_falha_partes": {},
    })


def falhas_da_tabela(tabela: pd.DataFrame) -> list[tuple[str, str]]:
    """As falhas ``(pagina, motivo)`` de :func:`avisar_falhas_do_lote` lidas da tabela do ``cposg``.

    É a tabela da pasta de ``retomada``.

    A linha sem recurso e a do numero; a do recurso com motivo, a das partes dele.
    """
    if tabela.empty:
        return []

    def coluna(nome: str) -> list[object]:
        return list(tabela[nome]) if nome in tabela.columns else [None] * len(tabela)

    # A linha do recurso tem ``processo``; ``processo_interno`` pode faltar nela, quando o bloco não traz o número.
    return [
        (f"partes do recurso {interno if isinstance(interno, str) else processo}", motivo)
        if isinstance(processo, str) else (f"processo {rotulo_da_celula(cnj)}", motivo)
        for cnj, processo, interno, motivo in zip(
            tabela["id_cnj"], coluna("processo"), coluna("processo_interno"), tabela[COLUNA_MOTIVO_FALHA], strict=True
        )
        if isinstance(motivo, str)
    ]


def avisar_falhas_do_lote(falhas: list[tuple[str, str]], sem_consulta: int, metodo: str) -> None:
    """Um ``UserWarning`` resumido com as falhas ``(pagina, motivo)``.

    Com ``sem_consulta`` (o lote parou pelo captcha), o aviso diz quantas paginas ficaram sem consulta.
    """
    motivos = {motivo for _, motivo in falhas}
    frases = [
        f"Cada uma sai com o motivo em {COLUNA_MOTIVO_FALHA}: o numero numa linha so com id_cnj, a pagina "
        "de partes no recurso, com partes=None."
    ]
    if sem_consulta:
        frases.append(
            f"O captcha falhou em {MAX_FALHAS_DE_CAPTCHA_SEGUIDAS} paginas seguidas (recusado em todas as "
            "tentativas, ou HTTP 401 mesmo depois de aceito), e o lote parou: "
            f"{sem_consulta} pagina(s) ficaram sem consulta, com {MOTIVO_CAPTCHA_ESGOTADO}."
        )
    if motivos - MOTIVOS_DEFINITIVOS:
        frases.append("Rode o cposg de novo mais tarde para os que falharam.")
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
    """Baixa resultado + partes de cada numero.

    A falha de uma pagina que vira linha (:meth:`_Lote.pagina`) deixa o numero, ou o
    recurso, sem dados, e o lote segue. Com o captcha falhando em
    :data:`MAX_FALHAS_DE_CAPTCHA_SEGUIDAS` paginas seguidas, o lote para: as
    paginas que faltam, do numero corrente e dos seguintes, saem
    ``captcha_esgotado`` sem requisicao. Um unico ``UserWarning`` no fim
    resume as falhas, inclusive o numero que o portal diz nao ter
    (``nao_encontrado``), com ``metodo`` na abertura.

    Retorna uma lista alinhada com ``numeros``; cada item e::

        {
            "id_cnj": numero,
            "resultado": html | None,
            "partes": {numero_tjmg: html | None},
            "motivo_falha": motivo | None,
            "motivo_falha_partes": {numero_tjmg: motivo | None},
        }

    ``motivo_falha`` e o da pagina de resultado (vocabulario de
    :data:`juscraper.core.failures.MOTIVOS_FALHA`), tambem com HTML:
    ``nao_encontrado`` para "Nenhum processo encontrado" e
    ``resposta_inesperada`` para a pagina sem recurso que nao e esse aviso
    (:func:`~.cposg_parse.motivo_do_resultado`). ``motivo_falha_partes`` tem
    as chaves de ``partes``.
    """
    out, sem_consulta = baixar_numeros(numeros, request_fn, sleep_time=sleep_time)
    falhas: list[tuple[str, str]] = []
    for item in out:
        if item["motivo_falha"]:
            falhas.append((f"processo {rotulo_da_celula(item['id_cnj'])}", item["motivo_falha"]))
        falhas += [(f"partes do recurso {n}", m) for n, m in item["motivo_falha_partes"].items() if m]
    avisar_falhas_do_lote(falhas, sem_consulta, metodo)
    return out


def baixar_numeros(
    numeros: list[str],
    request_fn: RequestFn,
    *,
    sleep_time: float,
    retomada: Retomada | None = None,
    tabela_do_item: Callable[[dict[str, Any]], pd.DataFrame] | None = None,
) -> tuple[list[dict], int]:
    """Os itens de :func:`cposg_download`, sem o aviso, e quantas paginas o captcha deixou sem consulta.

    O laco e o de itens comum (:func:`~juscraper.core.failures.consultar_em_lote`).
    Com ``retomada``, cada numero vai para a pasta como
    ``tabela_do_item(item)`` (unidade ``item``), e o retorno traz so os
    numeros consultados nesta sessao. O numero invalido da colecao
    (:data:`~.schemas.DIGITOS_TJMG`) sai ``entrada_invalida`` no laco, sem
    pedido nem espera.
    """
    lote = _Lote(request_fn, sleep_time)
    consultas = consultar_em_lote(
        tqdm(numeros, desc="TJMG cposg"),
        lote.numero,
        _sem_pedido,
        sleep_time=0,  # o intervalo e por pagina, no _Lote
        retomada=retomada,
        # O numero recusado sai de ``_sem_pedido``, sem ``id_cnj``: a pasta o recebe com o da entrada.
        tabela_do_item=(
            None if tabela_do_item is None
            else lambda numero, consulta: tabela_do_item({**consulta.item, "id_cnj": numero})
        ),
        valido=_numero_valido,
    )
    itens = [consulta.item for consulta in consultas]
    # Sem retomada, os itens seguem a entrada; com ela, o lote encerrado levanta antes, e os sem pedido nao voltam.
    for item, numero in zip(itens, numeros, strict=False):
        if item["id_cnj"] is None:
            item["id_cnj"] = numero
    return itens, lote.sem_consulta
