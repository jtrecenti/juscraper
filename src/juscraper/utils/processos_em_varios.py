"""A consulta de processos de vários tribunais numa chamada só, por trás de ``jus.cpopg`` e ``jus.cposg``.

Cada número vai ao raspador do tribunal dele (:func:`~juscraper.common.cnj.tribunal_do_cnj`). O raspador de
cada sigla vem da fábrica que a fachada passa (``jus.scraper``): a orquestração não conhece o registro dos
raspadores. O laço de um tribunal por vez e o ``ColetaParcialError`` são os de ``jus.cjsg``
(:mod:`juscraper.utils.varios_tribunais`).
"""
from __future__ import annotations

import inspect
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypeVar, cast

from juscraper.common.avisos import avisar, listar_com_resto
from juscraper.common.cnj import clean_cnj, tribunal_do_cnj
from juscraper.core.failures import MOTIVO_ENTRADA_INVALIDA, MOTIVO_SEM_CONSULTA
from juscraper.utils.varios_tribunais import Resultado, falha_parcial, pasta, um_tribunal_por_vez

if TYPE_CHECKING:
    import pandas as pd

Metodo = Literal["cpopg", "cposg"]


@dataclass
class Pedido:
    """Um número pedido: como veio, o tribunal dele e, quando fica sem pedido, o motivo.

    ``cnj`` é o número só com os dígitos, ``None`` no inválido; ``tribunal`` é a sigla em
    maiúsculas, ``None`` no número que não é de um tribunal.
    """

    numero: object
    cnj: str | None
    tribunal: str | None
    motivo_falha: str | None = None


@dataclass
class Roteamento:
    """Os números pedidos, um por número, na ordem, e os raspadores dos tribunais que têm a consulta.

    ``sem_consulta`` leva a sigla do tribunal sem a consulta ao motivo, para o aviso.
    """

    pedidos: list[Pedido] = field(default_factory=list)
    raspadores: dict[str, Any] = field(default_factory=dict)
    sem_consulta: dict[str, str] = field(default_factory=dict)

    def cnjs(self, sigla: str) -> list[str]:
        """Os CNJs a pedir ao tribunal, só com os dígitos, na ordem."""
        return [p.cnj for p in self.pedidos if p.tribunal == sigla and p.motivo_falha is None and p.cnj]

    def marcar_sem_consulta(self, sigla: str, motivo: str) -> None:
        """Tira o tribunal da consulta: os números dele saem ``sem_consulta``, e o motivo vai para o aviso."""
        self.sem_consulta[sigla] = motivo
        self.raspadores.pop(sigla, None)
        for pedido in self.pedidos:
            if pedido.tribunal == sigla:
                pedido.motivo_falha = MOTIVO_SEM_CONSULTA


_R = TypeVar("_R")


def consultar_em_varios(
    fabrica: Callable[[str], Any],
    metodo: Metodo,
    processos: object,
    retomada: str | Path | None,
    juntar: Callable[[Roteamento, list[Resultado]], _R],
    **parametros: object,
) -> _R:
    """O corpo de ``jus.cpopg`` e ``jus.cposg``, que documentam o comportamento.

    ``parametros`` são os informados (``download_pecas`` e ``diretorio``), repassados ao método de cada
    tribunal; ``retomada`` vai a cada um como a subpasta com a sigla dele. ``juntar`` monta o retorno com os
    pedidos e o resultado de cada tribunal (o ``ColetaParcialError`` no que falhou no meio).
    """
    rotulo = f"jus.{metodo}()"
    roteamento = rotear(fabrica, metodo, processos)
    _recusar_parametros_que_faltam(rotulo, metodo, roteamento.raspadores, parametros)

    def coletar(sigla: str, raspador: object) -> object:
        return getattr(raspador, metodo)(roteamento.cnjs(sigla), **parametros, **pasta(retomada, sigla))

    resultados, falhas = um_tribunal_por_vez(rotulo, dict(roteamento.raspadores), coletar)
    # O método que só levanta ``NotImplementedError`` (o ``cpopg`` do TJBA, por captcha) não é
    # falha: é tribunal sem a consulta.
    for sigla, _, erro in [falha for falha in falhas if isinstance(falha[2], NotImplementedError)]:
        roteamento.marcar_sem_consulta(sigla, str(erro))
    falhas = [falha for falha in falhas if not isinstance(falha[2], NotImplementedError)]
    _avisar_sem_pedido(rotulo, roteamento)
    if not falhas:
        return juntar(roteamento, resultados)

    def juntado() -> pd.DataFrame:
        return cast("pd.DataFrame", juntar(roteamento, resultados))

    raise falha_parcial(rotulo, resultados, falhas, retomada, juntado) from falhas[0][2]


def rotear(fabrica: Callable[[str], Any], metodo: Metodo, processos: object) -> Roteamento:
    """Os pedidos, sem repetir número, e os raspadores; o inválido e o de tribunal sem ``metodo`` ficam sem pedido."""
    roteamento = Roteamento()
    vistos: set[str] = set()
    for numero in _numeros(processos, metodo):
        tribunal = tribunal_do_cnj(numero)
        if tribunal is None:
            roteamento.pedidos.append(Pedido(numero, None, None, MOTIVO_ENTRADA_INVALIDA))
            continue
        cnj = clean_cnj(numero)  # type: ignore[arg-type] # tribunal_do_cnj só reconhece texto
        if cnj in vistos:
            continue
        vistos.add(cnj)
        if tribunal not in roteamento.raspadores and tribunal not in roteamento.sem_consulta:
            _abrir_raspador(fabrica, metodo, tribunal, roteamento)
        motivo = MOTIVO_SEM_CONSULTA if tribunal in roteamento.sem_consulta else None
        roteamento.pedidos.append(Pedido(numero, cnj, tribunal, motivo))
    return roteamento


def _numeros(processos: object, metodo: Metodo) -> list[object]:
    """Os números de ``processos`` (texto ou coleção de textos), na ordem, como foram pedidos."""
    if isinstance(processos, str):
        return [processos]
    # O DataFrame inteiro se itera pelos nomes das colunas, não pelos números.
    if isinstance(processos, (bytes, dict)) or not isinstance(processos, Iterable) or hasattr(processos, "columns"):
        raise TypeError(
            f"jus.{metodo}(): 'processos' recebe um número CNJ ou uma coleção deles (lista, tupla, a coluna de "
            f"um DataFrame), não {type(processos).__name__}."
        )
    return list(processos)


def _abrir_raspador(fabrica: Callable[[str], Any], metodo: Metodo, sigla: str, roteamento: Roteamento) -> None:
    """Guarda o raspador da sigla, ou o motivo de ela ficar sem consulta: sem raspador ou sem ``metodo``."""
    try:
        raspador = fabrica(sigla.lower())
    except ValueError:
        # A sigla bloqueada por captcha (TRF2, TRF4) tem o motivo em ``jus.scraper(sigla)``.
        roteamento.sem_consulta[sigla] = f"o juscraper não tem raspador do {sigla}"
        return
    if callable(getattr(raspador, metodo, None)):
        roteamento.raspadores[sigla] = raspador
        return
    roteamento.sem_consulta[sigla] = f"o raspador do {sigla} não tem {metodo}"
    if callable(fechar := getattr(raspador, "close", None)):
        fechar()


def _recusar_parametros_que_faltam(
    rotulo: str, metodo: Metodo, raspadores: dict[str, Any], parametros: dict[str, object]
) -> None:
    """``ValueError`` com os tribunais cujo ``metodo`` não tem algum dos ``parametros``, antes de qualquer pedido."""
    faltas = []
    for nome in parametros:
        sem = [
            sigla
            for sigla, raspador in raspadores.items()
            if nome not in inspect.signature(getattr(raspador, metodo)).parameters
        ]
        if sem:
            faltas.append(f"{nome} ({', '.join(sem)})")
    if faltas:
        raise ValueError(
            f"{rotulo}: parâmetro que o {metodo} de algum tribunal da lista não tem: "
            + "; ".join(faltas)
            + ". Tire o parâmetro ou os números desses tribunais; nenhum pedido foi feito."
        )


def _avisar_sem_pedido(rotulo: str, roteamento: Roteamento) -> None:
    """Um ``UserWarning`` com os números sem pedido: os inválidos e os de tribunal sem a consulta, com o motivo."""
    invalidos = [repr(p.numero) for p in roteamento.pedidos if p.motivo_falha == MOTIVO_ENTRADA_INVALIDA]
    partes = []
    if invalidos:
        partes.append(f"{len(invalidos)} inválido(s), {listar_com_resto(invalidos[:3], len(invalidos))}")
    for sigla, motivo in roteamento.sem_consulta.items():
        quantos = sum(p.tribunal == sigla for p in roteamento.pedidos)
        partes.append(f"{quantos} do {sigla} ({MOTIVO_SEM_CONSULTA}: {motivo})")
    if partes:
        avisar(f"{rotulo}: números sem pedido: " + "; ".join(partes) + ". Eles saem com o motivo em motivo_falha.")
