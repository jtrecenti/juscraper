"""A consulta de processos de vários tribunais numa chamada só, por trás de ``jus.cpopg`` e ``jus.cposg``.

Cada número vai ao raspador do tribunal dele (:func:`~juscraper.common.cnj.tribunal_do_cnj`). O raspador de
cada sigla vem da fábrica que a fachada passa (``jus.scraper``): a orquestração não conhece o registro dos
raspadores. A saída de cada um vai ao formato comum pela função que a classe dele declara em
``PADRAO_DA_CONSULTA`` (:mod:`juscraper.utils.consulta_padrao`). O laço de um tribunal por vez e o
``ColetaParcialError`` são os de ``jus.cjsg`` (:mod:`juscraper.utils.varios_tribunais`).
"""
from __future__ import annotations

import dataclasses
import inspect
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from juscraper.common.avisos import avisar, listar_com_resto
from juscraper.common.cnj import clean_cnj, cnj_formatado, numero_de_processo_valido, tribunal_do_cnj
from juscraper.common.sob_demanda import pd
from juscraper.core.exceptions import causa_original
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_RESPOSTA_INESPERADA,
    MOTIVO_SEM_CONSULTA,
    motivo_falha_ou_inesperada,
)
from juscraper.core.tabelas import tabela
from juscraper.schemas.consulta import IDS_CNJ_DO_LOTE
from juscraper.schemas.lote import Recusa
from juscraper.utils.consulta_padrao import CHAVE, COLUNAS_DAS_TABELAS, Padronizar, Tabelas
from juscraper.utils.varios_tribunais import (
    Resultado,
    com_tribunal,
    falha_parcial,
    fechar,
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

    metodo: Metodo
    pedidos: list[Pedido] = field(default_factory=list)
    raspadores: dict[str, Any] = field(default_factory=dict)
    padroes: dict[str, Padronizar] = field(default_factory=dict)
    sem_consulta: dict[str, str] = field(default_factory=dict)
    falhas: dict[str, str] = field(default_factory=dict)

    @property
    def rotulo(self) -> str:
        """O começo das mensagens: ``jus.cpopg()`` ou ``jus.cposg()``."""
        return f"jus.{self.metodo}()"

    def cnjs(self, sigla: str) -> list[str]:
        """Os CNJs a pedir ao tribunal com a consulta, só com os dígitos, na ordem."""
        return [p.cnj for p in self.pedidos if p.tribunal == sigla and p.cnj]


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
            fechar(raspador)
        raise

    def coletar(sigla: str, raspador: object) -> object:
        argumentos = {**parametros, **pasta(retomada, sigla)}
        if (diretorio := parametros.get("diretorio")) is not None:
            argumentos["diretorio"] = Path(str(diretorio)) / sigla.lower()
        return getattr(raspador, metodo)(roteamento.cnjs(sigla), **argumentos)

    resultados, falhas = um_tribunal_por_vez(
        roteamento.rotulo, roteamento.raspadores, roteamento.raspadores.__getitem__, coletar
    )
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
    roteamento = Roteamento(metodo)
    vistos: set[str] = set()
    for numero in _numeros(processos, metodo):
        tribunal = tribunal_do_cnj(numero)
        if tribunal is None or not numero_de_processo_valido(numero):
            roteamento.pedidos.append(Pedido(numero, None, None, MOTIVO_ENTRADA_INVALIDA))
            continue
        cnj = clean_cnj(numero)
        if cnj in vistos:
            continue
        vistos.add(cnj)
        if tribunal not in roteamento.raspadores and tribunal not in roteamento.sem_consulta:
            _abrir_raspador(fabrica, metodo, tribunal, roteamento)
        motivo = MOTIVO_SEM_CONSULTA if tribunal in roteamento.sem_consulta else None
        roteamento.pedidos.append(Pedido(numero, cnj, tribunal, motivo))
    return roteamento


def _numeros(processos: object, metodo: Metodo) -> list[object]:
    """Os números de ``processos`` na ordem, pela regra do ``id_cnj`` de toda consulta (a célula vazia, ``None``)."""
    lote = dataclasses.replace(
        IDS_CNJ_DO_LOTE,
        recusa=Recusa(f"jus.{metodo}(): 'processos' recebe um número CNJ ou uma coleção deles", coluna="id_cnj"),
    )
    return cast("list[object]", lote.validar(processos))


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
    # ``PADRAO_DA_CONSULTA`` lista só os métodos que consultam: o ``sem_cpopg`` e o ``cpopg`` do TJBA, que só
    # levantam, ficam fora dele (``tests/test_processos_varios_tribunais.py`` confere).
    if callable(consultar) and padronizar is not None:
        roteamento.raspadores[sigla] = raspador
        roteamento.padroes[sigla] = padronizar
        return
    roteamento.sem_consulta[sigla] = f"o juscraper não tem o {metodo} do {sigla}"
    fechar(raspador)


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
    # A posição de cada número válido pedido, pelo ``id_cnj``: o número diz o tribunal.
    posicao = {_id_cnj(p): ordem for ordem, p in enumerate(roteamento.pedidos) if p.cnj}
    por_tabela: dict[str, list[pd.DataFrame]] = {nome: [] for nome in COLUNAS_DAS_TABELAS}
    for sigla, resultado in resultados:
        # O parcial que não pôde ser lido vem vazio: os números do tribunal saem com o motivo da falha.
        saida: object = lido(roteamento.rotulo, resultado, dict)
        if isinstance(saida, dict) and not saida:
            continue
        for nome, padronizada in roteamento.padroes[sigla](saida).items():
            por_tabela.setdefault(nome, []).append(
                com_tribunal(padronizada, sigla).assign(_ordem=padronizada["id_cnj"].map(posicao))
            )
    por_tabela["processos"].append(_sem_resposta(roteamento, por_tabela["processos"]))
    return {
        nome: _na_ordem(
            juntar_com_colunas(tabelas, ("tribunal", *COLUNAS_DAS_TABELAS.get(nome, CHAVE))), depois=len(posicao)
        )
        for nome, tabelas in por_tabela.items()
    }


def _id_cnj(pedido: Pedido) -> object:
    """O número pedido como sai em ``id_cnj``: com a máscara, ou como veio no inválido."""
    return cnj_formatado(pedido.numero) if pedido.cnj else pedido.numero


def _sem_resposta(roteamento: Roteamento, processos: list[pd.DataFrame]) -> pd.DataFrame:
    """As linhas dos números que nenhum tribunal devolveu, com o motivo, e a posição do pedido em ``_ordem``."""
    devolvidos = {
        (tribunal, id_cnj)
        for devolvida in processos
        for tribunal, id_cnj in zip(devolvida["tribunal"], devolvida["id_cnj"], strict=True)
    }
    linhas = [
        {
            "tribunal": pedido.tribunal,
            "id_cnj": _id_cnj(pedido),
            "processo": None,
            COLUNA_MOTIVO_FALHA: pedido.motivo_falha
            or roteamento.falhas.get(pedido.tribunal or "", MOTIVO_RESPOSTA_INESPERADA),
            "_ordem": ordem,
        }
        for ordem, pedido in enumerate(roteamento.pedidos)
        if pedido.motivo_falha or (pedido.tribunal, _id_cnj(pedido)) not in devolvidos
    ]
    return tabela(linhas, ["tribunal", "id_cnj", "_ordem"])


def _na_ordem(junta: pd.DataFrame, depois: int) -> pd.DataFrame:
    """As linhas na ordem dos pedidos (``_ordem``), sem mudar a das de um mesmo número; ``pagina`` em ``Int64``.

    A linha de número que não foi pedido (sem ``_ordem``) vai para o fim (``depois``).
    """
    if "pagina" in junta:
        junta = junta.assign(pagina=junta["pagina"].astype("Int64"))
    if "_ordem" in junta:
        junta = junta.assign(_ordem=junta["_ordem"].fillna(depois)).sort_values("_ordem", kind="stable")
    return junta.drop(columns="_ordem", errors="ignore").reset_index(drop=True)
