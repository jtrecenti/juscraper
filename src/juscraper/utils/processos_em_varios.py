"""A consulta de processos de vários tribunais numa chamada só, por trás de ``jus.cpopg`` e ``jus.cposg``.

Cada número vai ao raspador do tribunal dele (:func:`~juscraper.common.cnj.tribunal_do_cnj`). O raspador de
cada sigla vem da fábrica que a fachada passa (``jus.scraper``): a orquestração não conhece o registro dos
raspadores. A saída de cada um vai ao formato comum pela função que a classe dele declara em
``PADRAO_DA_CONSULTA`` (:mod:`juscraper.utils.consulta_padrao`). O laço de um tribunal por vez e o
``ColetaParcialError`` são os de ``jus.cjsg`` (:mod:`juscraper.utils.varios_tribunais`).
"""
from __future__ import annotations

import inspect
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, NoReturn, cast

import pandas as pd

from juscraper.common.avisos import avisar, listar_com_resto
from juscraper.common.cnj import clean_cnj, cnj_formatado, tribunal_do_cnj
from juscraper.core.exceptions import causa_original
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_RESPOSTA_INESPERADA,
    MOTIVO_SEM_CONSULTA,
    motivo_falha_ou_inesperada,
)
from juscraper.utils.consulta_padrao import CHAVE, COLUNAS_DAS_TABELAS, Padronizar, Tabelas
from juscraper.utils.varios_tribunais import (
    Resultado,
    com_tribunal,
    falha_parcial,
    juntar_com_colunas,
    lido,
    pasta,
    um_tribunal_por_vez,
)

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
    """Os números pedidos, um por número, na ordem, e o raspador e o formato de cada tribunal com a consulta.

    ``sem_consulta`` leva a sigla do tribunal sem a consulta ao motivo, para o aviso; ``falhas``, a sigla
    do tribunal que falhou ao motivo, para os números dele que não vieram.
    """

    rotulo: str
    pedidos: list[Pedido] = field(default_factory=list)
    raspadores: dict[str, Any] = field(default_factory=dict)
    padroes: dict[str, Padronizar] = field(default_factory=dict)
    sem_consulta: dict[str, str] = field(default_factory=dict)
    falhas: dict[str, str] = field(default_factory=dict)

    def cnjs(self, sigla: str) -> list[str]:
        """Os CNJs a pedir ao tribunal, só com os dígitos, na ordem."""
        return [p.cnj for p in self.pedidos if p.tribunal == sigla and p.motivo_falha is None and p.cnj]


def consultar_em_varios(
    fabrica: Callable[[str], Any],
    metodo: Metodo,
    processos: object,
    retomada: str | Path | None,
    **parametros: object,
) -> Tabelas:
    """O corpo de ``jus.cpopg`` e ``jus.cposg``, que documentam o comportamento.

    ``parametros`` são os informados (``download_pecas`` e ``diretorio``), repassados ao método de cada
    tribunal; ``retomada`` e ``diretorio`` vão a cada um como a subpasta com a sigla dele.
    """
    roteamento = rotear(fabrica, metodo, processos)
    try:
        _recusar_parametros_que_faltam(roteamento.rotulo, metodo, roteamento.raspadores, parametros)
    except ValueError:
        for raspador in roteamento.raspadores.values():
            _fechar(raspador)
        raise

    def coletar(sigla: str, raspador: object) -> object:
        argumentos = {**parametros, **pasta(retomada, sigla)}
        if (diretorio := parametros.get("diretorio")) is not None:
            argumentos["diretorio"] = Path(str(diretorio)) / sigla.lower()
        return getattr(raspador, metodo)(roteamento.cnjs(sigla), **argumentos)

    resultados, falhas = um_tribunal_por_vez(roteamento.rotulo, roteamento.raspadores, coletar)
    for sigla, _, erro in falhas:
        roteamento.falhas[sigla] = motivo_falha_ou_inesperada(causa_original(erro))
    _avisar_sem_pedido(roteamento)
    if not falhas:
        return juntar(roteamento, resultados)

    def juntado() -> pd.DataFrame:
        # ``ColetaParcialError`` tipa o resultado como tabela; aqui ele é o dicionário de tabelas, como no retorno.
        return cast("pd.DataFrame", juntar(roteamento, resultados))

    raise falha_parcial(roteamento.rotulo, resultados, falhas, retomada, juntado) from falhas[0][2]


def rotear(fabrica: Callable[[str], Any], metodo: Metodo, processos: object) -> Roteamento:
    """Os pedidos, sem repetir número, e os raspadores; o inválido e o de tribunal sem ``metodo`` ficam sem pedido."""
    roteamento = Roteamento(rotulo=f"jus.{metodo}()")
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
    """Guarda o raspador e o formato da sigla, ou o motivo de ela ficar sem consulta: sem raspador ou sem ``metodo``."""
    try:
        raspador = fabrica(sigla.lower())
    except ValueError:
        # A sigla bloqueada por captcha (TRF2, TRF4) tem o motivo em ``jus.scraper(sigla)``.
        roteamento.sem_consulta[sigla] = f"o juscraper não tem raspador do {sigla}"
        return
    consultar = getattr(raspador, metodo, None)
    padronizar = getattr(type(raspador), "PADRAO_DA_CONSULTA", {}).get(metodo)
    if callable(consultar) and not _so_levanta(consultar) and padronizar is not None:
        roteamento.raspadores[sigla] = raspador
        roteamento.padroes[sigla] = padronizar
        return
    roteamento.sem_consulta[sigla] = f"o juscraper não tem o {metodo} do {sigla}"
    _fechar(raspador)


def _fechar(raspador: object) -> None:
    """Fecha o raspador que não vai consultar (a sessão, o navegador)."""
    if callable(fechar := getattr(raspador, "close", None)):
        fechar()


def _so_levanta(consultar: Callable[..., object]) -> bool:
    """O método anotado ``-> NoReturn``, que só levanta ``NotImplementedError`` (``sem_cpopg``, o ``cpopg`` do TJBA)."""
    # Sem avaliar as anotações: as de muitos módulos só existem sob ``TYPE_CHECKING``.
    return inspect.signature(consultar).return_annotation in {NoReturn, "NoReturn"}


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


def _avisar_sem_pedido(roteamento: Roteamento) -> None:
    """Um ``UserWarning`` com os números sem pedido: os inválidos e os de tribunal sem a consulta, com o motivo."""
    invalidos = [repr(p.numero) for p in roteamento.pedidos if p.motivo_falha == MOTIVO_ENTRADA_INVALIDA]
    partes = []
    if invalidos:
        partes.append(f"{len(invalidos)} inválido(s), {listar_com_resto(invalidos[:3], len(invalidos))}")
    for sigla, motivo in roteamento.sem_consulta.items():
        quantos = sum(p.tribunal == sigla for p in roteamento.pedidos)
        partes.append(f"{quantos} do {sigla} ({MOTIVO_SEM_CONSULTA}: {motivo})")
    if partes:
        avisar(
            f"{roteamento.rotulo}: números sem pedido: " + "; ".join(partes)
            + ". Eles saem em processos com o motivo em motivo_falha."
        )


def juntar(roteamento: Roteamento, resultados: list[Resultado]) -> Tabelas:
    """As tabelas de todos os tribunais, cada uma com ``tribunal`` na frente e as linhas na ordem dos pedidos.

    ``processos`` tem todo número pedido: o que o tribunal não devolveu (sem pedido, tribunal que
    falhou) entra só com o número e o motivo.
    """
    por_tabela: dict[str, list[pd.DataFrame]] = {nome: [] for nome in COLUNAS_DAS_TABELAS}
    for sigla, resultado in resultados:
        # O parcial que não pôde ser lido vem vazio: os números do tribunal saem com o motivo da falha.
        saida: object = lido(roteamento.rotulo, resultado, dict)
        if isinstance(saida, dict) and not saida:
            continue
        for nome, tabela in roteamento.padroes[sigla](saida).items():
            por_tabela.setdefault(nome, []).append(com_tribunal(tabela, sigla))
    por_tabela["processos"].append(_sem_resposta(roteamento, por_tabela["processos"]))
    posicao = _posicao_dos_pedidos(roteamento)
    return {
        nome: _na_ordem(juntar_com_colunas(tabelas, ("tribunal", *COLUNAS_DAS_TABELAS.get(nome, CHAVE))), posicao)
        for nome, tabelas in por_tabela.items()
    }


def _id_cnj(pedido: Pedido) -> object:
    """O número pedido como sai em ``id_cnj``: com a máscara, ou como veio no inválido."""
    return cnj_formatado(pedido.numero) if pedido.cnj else pedido.numero


def _sem_resposta(roteamento: Roteamento, processos: list[pd.DataFrame]) -> pd.DataFrame:
    """As linhas dos números que nenhum tribunal devolveu, com o motivo, e a posição do pedido em ``_posicao``."""
    devolvidos = {
        (tribunal, id_cnj)
        for tabela in processos
        for tribunal, id_cnj in zip(tabela["tribunal"], tabela["id_cnj"], strict=True)
    }
    linhas = [
        {
            "tribunal": pedido.tribunal,
            "id_cnj": _id_cnj(pedido),
            "processo": None,
            COLUNA_MOTIVO_FALHA: pedido.motivo_falha
            or roteamento.falhas.get(pedido.tribunal or "", MOTIVO_RESPOSTA_INESPERADA),
            "_posicao": posicao,
        }
        for posicao, pedido in enumerate(roteamento.pedidos)
        if pedido.motivo_falha or (pedido.tribunal, _id_cnj(pedido)) not in devolvidos
    ]
    return pd.DataFrame(linhas, columns=None if linhas else ["tribunal", "id_cnj", "_posicao"])


def _posicao_dos_pedidos(roteamento: Roteamento) -> dict[tuple[object, object], int]:
    """A posição de cada número pedido válido, por ``(tribunal, id_cnj)``."""
    return {(p.tribunal, _id_cnj(p)): posicao for posicao, p in enumerate(roteamento.pedidos) if p.cnj}


def _na_ordem(tabela: pd.DataFrame, posicao: dict[tuple[object, object], int]) -> pd.DataFrame:
    """As linhas na ordem dos pedidos, sem mudar a ordem das de um mesmo número; ``pagina`` em ``Int64``.

    A linha sem resposta já traz a posição do pedido em ``_posicao``: a do número inválido, que pode não
    ser texto (nem chave de dicionário), não se procura.
    """
    if "pagina" in tabela:
        tabela = tabela.assign(pagina=tabela["pagina"].astype("Int64"))
    if tabela.empty:
        return tabela.drop(columns="_posicao", errors="ignore")
    ordem = (
        pd.to_numeric(tabela["_posicao"]).astype(float)
        if "_posicao" in tabela
        else pd.Series(float("nan"), index=tabela.index)
    )
    falta = ordem.isna()
    achada = pd.Series(
        [
            posicao.get(chave, len(posicao))
            for chave in zip(tabela.loc[falta, "tribunal"], tabela.loc[falta, "id_cnj"], strict=True)
        ],
        index=tabela.index[falta],
        dtype=float,
    )
    ordem = ordem.fillna(achada)
    tabela = tabela.assign(_ordem=ordem).sort_values("_ordem", kind="stable")
    return tabela.drop(columns=["_ordem", "_posicao"], errors="ignore").reset_index(drop=True)
