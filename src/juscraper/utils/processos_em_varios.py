"""A consulta de processos de vários tribunais numa chamada só: ``jus.cpopg``, ``jus.cposg`` e ``jus.vinculos``.

Cada número vai ao raspador do tribunal dele (:func:`~juscraper.common.cnj.tribunais_do_cnj`); o que pode estar em
dois, como o da Justiça Federal de Minas, vai ao segundo se o primeiro não o tem. O raspador de
cada sigla vem da fábrica que a fachada passa (``jus.scraper``): a orquestração não conhece o registro dos
raspadores. A saída de cada um vai ao formato comum pela função que a classe dele declara em
``PADRAO_DA_CONSULTA`` (:mod:`juscraper.utils.consulta_padrao`); a do ``vinculos`` já é a mesma tabela em todos
(:mod:`juscraper.utils.vinculos`). O laço de um tribunal por vez e o
``ColetaParcialError`` são os de ``jus.cjsg`` (:mod:`juscraper.utils.varios_tribunais`).
"""
from __future__ import annotations

import dataclasses
import inspect
import json
import warnings
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Literal, TypeVar, cast

from juscraper.common.avisos import avisar, listar_com_resto
from juscraper.common.cnj import clean_cnj, cnj_formatado, format_cnj, numero_de_processo_valido, tribunais_do_cnj
from juscraper.common.identidade import impressao_dos_itens
from juscraper.common.sob_demanda import pd
from juscraper.core.download import gravar_arquivo
from juscraper.core.exceptions import ColetaParcialError, ProcessoEmOutroTribunalWarning, causa_original
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    MOTIVO_SEM_CONSULTA,
    MOTIVOS_QUE_ENCERRAM,
    motivo_falha_ou_inesperada,
)
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.tabelas import tabela
from juscraper.schemas.consulta import IDS_CNJ_DO_LOTE
from juscraper.schemas.lote import Recusa
from juscraper.utils.consulta_padrao import CHAVE, COLUNAS_DAS_TABELAS, Padronizar, Tabelas
from juscraper.utils.varios_tribunais import (
    Resultado,
    com_tribunal,
    falha_parcial,
    faltas,
    fechar,
    juntar_com_colunas,
    lido,
    pasta,
    um_tribunal_por_vez,
)
from juscraper.utils.vinculos import (
    COLUNAS_VINCULOS,
    linha_sem_informacao,
    motivos_dos_graus_parados,
    tabela_de_vinculos,
)

Metodo = Literal["cpopg", "cposg", "vinculos"]

_T = TypeVar("_T")


@dataclass
class Pedido:
    """Um número pedido: como veio, o tribunal dele e, quando fica sem pedido, o motivo.

    ``cnj`` é o número só com os dígitos, ``None`` no inválido; ``tribunal`` é a sigla em
    maiúsculas, ``None`` no número que não é de um tribunal. ``repasse`` é o outro tribunal que
    pode ter o processo, para quando ``tribunal`` não o tem.
    """

    numero: object
    cnj: str | None
    tribunal: str | None
    motivo_falha: str | None = None
    repasse: str | None = None


@dataclass
class Roteamento:
    """Os números pedidos, um por número, na ordem, e o raspador de cada tribunal com a consulta.

    ``sem_consulta`` leva a sigla do tribunal sem a consulta ao motivo, para o aviso; ``falhas``, a sigla
    do tribunal que falhou ao motivo, para os números dele que não vieram.
    """

    metodo: Metodo
    fabrica: Callable[[str], Any]
    pedidos: list[Pedido] = field(default_factory=list)
    raspadores: dict[str, Any] = field(default_factory=dict)
    sem_consulta: dict[str, str] = field(default_factory=dict)
    falhas: dict[str, str] = field(default_factory=dict)

    @property
    def rotulo(self) -> str:
        """O começo das mensagens: ``jus.cpopg()``, ``jus.cposg()`` ou ``jus.vinculos()``."""
        return f"jus.{self.metodo}()"

    def cnjs(self, sigla: str) -> list[str]:
        """Os CNJs a pedir ao tribunal com a consulta, só com os dígitos, na ordem."""
        return [p.cnj for p in self.pedidos if p.tribunal == sigla and p.cnj]

    def com_repasse(self) -> list[str]:
        """Os tribunais que passam a outro o número que não têm: vêm antes, para o outro ser consultado uma vez só."""
        return [sigla for sigla in self.raspadores if any(p.tribunal == sigla and p.repasse for p in self.pedidos)]

    def abrir(self, sigla: str) -> object:
        """O raspador da sigla, já aberto para os números dela ou aberto agora, para os que outro lhe passou."""
        if sigla not in self.raspadores:
            self.raspadores[sigla] = self.fabrica(sigla.lower())
        return self.raspadores[sigla]

    def so_dele(self, sigla: str, tabela_lida: pd.DataFrame) -> pd.DataFrame:
        """As linhas da tabela lida no tribunal ``sigla`` sem as dos números que seguiram para outro."""
        seguiram = {_id_cnj(p) for p in self.pedidos if p.cnj and p.tribunal != sigla}
        return tabela_lida[~tabela_lida["id_cnj"].isin(seguiram)] if seguiram else tabela_lida


def consultar_em_varios(
    fabrica: Callable[[str], Any],
    metodo: Literal["cpopg", "cposg"],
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
        _recusar_parametros_que_faltam(roteamento, parametros)
    except ValueError:
        for raspador in roteamento.raspadores.values():
            fechar(raspador)
        raise

    def coletar(raspador: object, cnjs: list[str], subpasta: str) -> object:
        argumentos = {**parametros, **pasta(retomada, subpasta)}
        if (diretorio := parametros.get("diretorio")) is not None:
            argumentos["diretorio"] = Path(str(diretorio)) / subpasta.lower()
        return getattr(raspador, metodo)(cnjs, **argumentos)

    return _coletar_e_juntar(roteamento, retomada, coletar, juntar, "Eles saem em processos com")


def vinculos_em_varios(
    fabrica: Callable[[str], Any], processos: object, retomada: str | Path | None
) -> pd.DataFrame:
    """O corpo de ``jus.vinculos``, que documenta o comportamento; ``retomada`` tem uma subpasta por tribunal."""
    roteamento = rotear(fabrica, "vinculos", processos)

    def coletar(raspador: object, cnjs: list[str], subpasta: str) -> object:
        return getattr(raspador, roteamento.metodo)(cnjs, **pasta(retomada, subpasta))

    return _coletar_e_juntar(
        roteamento, retomada, coletar, juntar_vinculos, "Eles saem com situacao nao_informado e"
    )


def _coletar_e_juntar(
    roteamento: Roteamento,
    retomada: str | Path | None,
    coletar: Callable[[Any, list[str], str], object],
    juntar_resultados: Callable[[Roteamento, list[Resultado]], _T],
    onde_saem: str,
) -> _T:
    """``coletar(raspador, cnjs, subpasta)`` em cada tribunal e a junção; a falha de algum sobe no fim, com a junção.

    ``onde_saem`` começa a frase do aviso que diz onde ficam os números sem pedido.
    """
    primeiros = roteamento.com_repasse()
    resultados, falhas = um_tribunal_por_vez(
        roteamento.rotulo,
        primeiros,
        roteamento.abrir,
        lambda sigla, raspador: coletar(raspador, roteamento.cnjs(sigla), sigla),
    )
    seguintes = [sigla for sigla in roteamento.raspadores if sigla not in primeiros]
    proprios = {sigla: roteamento.cnjs(sigla) for sigla in seguintes}
    repassados = _repassar_nao_encontrados(roteamento, resultados)

    def coletar_com_o_repasse(sigla: str, raspador: object) -> object:
        lotes = [(sigla, proprios[sigla])] if sigla in proprios else []
        lotes += _lotes_do_repasse(retomada, sigla, repassados.get(sigla, []))
        return _coletar_lotes(roteamento, resultados, partial(coletar, raspador), sigla, lotes)

    dos_seguintes, outras_falhas = um_tribunal_por_vez(
        roteamento.rotulo, dict.fromkeys([*seguintes, *repassados]), roteamento.abrir, coletar_com_o_repasse
    )
    resultados += dos_seguintes
    falhas += outras_falhas
    for sigla, _, erro in falhas:
        roteamento.falhas[sigla] = motivo_falha_ou_inesperada(causa_original(erro))
    _avisar_sem_pedido(roteamento, onde_saem)
    _avisar_do_repasse(roteamento, primeiros, repassados)
    if not falhas:
        return juntar_resultados(roteamento, resultados)

    def juntado() -> pd.DataFrame:
        # ``ColetaParcialError`` tipa o resultado como tabela; o de ``jus.cpopg`` é o dicionário, como no retorno.
        return cast("pd.DataFrame", juntar_resultados(roteamento, resultados))

    raise falha_parcial(roteamento.rotulo, resultados, falhas, retomada, juntado) from falhas[0][2]


def _coletar_lotes(
    roteamento: Roteamento,
    resultados: list[Resultado],
    coletar: Callable[[list[str], str], object],
    sigla: str,
    lotes: list[tuple[str, list[str]]],
) -> object:
    """O resultado do último lote da sigla; os dos anteriores vão para ``resultados``.

    A pausa entre pedidos vale também entre os lotes. Se o portal bloqueou um deles, os números dos seguintes saem
    com o motivo, sem pedido.
    """
    intervalo = IntervaloEntrePedidos()
    sleep_time = getattr(roteamento.raspadores[sigla], "sleep_time", 0.0)
    resultado: object = None
    for subpasta, cnjs in lotes:
        if resultado is not None:
            if motivo := _motivo_que_encerrou(roteamento, sigla, resultado):
                roteamento.falhas[sigla] = motivo
                break
            resultados.append((sigla, resultado))
        # No repasse, o aviso é o de ``_avisar_do_repasse``: o outro tribunal já foi consultado.
        sem_o_aviso = warnings.catch_warnings(action="ignore", category=ProcessoEmOutroTribunalWarning)
        with intervalo.pedido(sleep_time), sem_o_aviso if subpasta != sigla else nullcontext():
            resultado = coletar(cnjs, subpasta)
    return resultado


def _lotes_do_repasse(retomada: str | Path | None, sigla: str, cnjs: list[str]) -> list[tuple[str, list[str]]]:
    """A subpasta e os CNJs de cada lote que outro tribunal passou a ``sigla``.

    A lista cresce quando a repetição da coleta resolve uma falha do outro tribunal, e a pasta de uma lista não serve
    a outra: os lotes ficam num arquivo da ``retomada``, e só os números novos vão num lote novo.
    """
    if not cnjs:
        return []
    lotes: list[list[str]] = []
    if retomada is not None:
        registro = Path(retomada) / f"{sigla.lower()}-repasse.json"
        gravados = json.loads(registro.read_text(encoding="utf-8")) if registro.exists() else []
        lotes = [lote for lote in gravados if set(lote) <= set(cnjs)]
        ja_pedidos = {cnj for lote in lotes for cnj in lote}
        if novos := [cnj for cnj in cnjs if cnj not in ja_pedidos]:
            lotes.append(novos)
            gravar_arquivo(json.dumps(lotes).encode("utf-8"), registro)
    return [(f"{sigla}-repasse-{impressao_dos_itens(lote)[:8]}", lote) for lote in lotes or [cnjs]]


def _repassar_nao_encontrados(roteamento: Roteamento, resultados: Sequence[Resultado]) -> dict[str, list[str]]:
    """Passa ao tribunal seguinte o número que o primeiro não tem; devolve os CNJs de cada tribunal que os recebe."""
    repassados: dict[str, list[str]] = {}
    for sigla, resultado in resultados:
        com_repasse = [p for p in roteamento.pedidos if p.tribunal == sigla and p.cnj and p.repasse]
        ausentes = _nao_encontrados(roteamento, sigla, resultado) if com_repasse else set()
        for pedido in com_repasse:
            if pedido.cnj and pedido.repasse and _id_cnj(pedido) in ausentes:
                pedido.tribunal = pedido.repasse
                repassados.setdefault(pedido.tribunal, []).append(pedido.cnj)
    return repassados


def _avisar_do_repasse(roteamento: Roteamento, primeiros: list[str], repassados: dict[str, list[str]]) -> None:
    """Avisa dos números que vieram do segundo tribunal: o primeiro também não mostra o que está sob sigilo."""
    for sigla, cnjs in repassados.items():
        numeros = [format_cnj(cnj) for cnj in cnjs]
        primeiro = " ou ".join(primeiros)
        avisar(
            f"{roteamento.rotulo}: {len(numeros)} número(s) que o {primeiro} não mostrou foram procurados no {sigla}: "
            f"{listar_com_resto(numeros[:3], len(numeros))}. Se o processo estiver sob sigilo no {primeiro}, o que o "
            f"{sigla} traz pode ser uma cópia sem o andamento atual.",
            ProcessoEmOutroTribunalWarning,
        )


def _nao_encontrados(roteamento: Roteamento, sigla: str, resultado: object) -> set[object]:
    """Os ``id_cnj`` que o tribunal respondeu não ter."""
    return {cnj for cnj, motivo in _motivos_lidos(roteamento, sigla, resultado) if motivo == MOTIVO_NAO_ENCONTRADO}


def _motivo_que_encerrou(roteamento: Roteamento, sigla: str, resultado: object) -> str | None:
    """O motivo que parou o lote antes do fim (o bloqueio), se foi o caso."""
    motivos = (motivo for _, motivo in _motivos_lidos(roteamento, sigla, resultado))
    return next((motivo for motivo in motivos if motivo in MOTIVOS_QUE_ENCERRAM), None)


def _motivos_lidos(roteamento: Roteamento, sigla: str, resultado: object) -> list[tuple[object, Any]]:
    """O ``id_cnj`` e o ``motivo_falha`` de cada linha que o tribunal devolveu."""
    if roteamento.metodo == "vinculos":
        lida = lido(roteamento.rotulo, resultado, pd.DataFrame)
    else:
        saida: object = lido(roteamento.rotulo, resultado, dict)
        if isinstance(saida, dict) and not saida:
            return []
        lida = _padronizar(roteamento, sigla)(saida)["processos"]
    return [] if lida.empty else list(zip(lida["id_cnj"], lida[COLUNA_MOTIVO_FALHA], strict=True))


def _padronizar(roteamento: Roteamento, sigla: str) -> Padronizar:
    """A função que leva a saída do raspador da sigla ao formato comum."""
    padronizar: Padronizar = type(roteamento.raspadores[sigla]).PADRAO_DA_CONSULTA[roteamento.metodo]
    return padronizar


def rotear(fabrica: Callable[[str], Any], metodo: Metodo, processos: object) -> Roteamento:
    """Os pedidos, sem repetir número, e os raspadores; o inválido e o de tribunal sem ``metodo`` ficam sem pedido."""
    roteamento = Roteamento(metodo, fabrica)
    vistos: set[str] = set()
    for numero in _numeros(processos, metodo):
        candidatos = tribunais_do_cnj(numero)
        if not candidatos or not numero_de_processo_valido(numero):
            roteamento.pedidos.append(Pedido(numero, None, None, MOTIVO_ENTRADA_INVALIDA))
            continue
        cnj = clean_cnj(numero)
        if cnj in vistos:
            continue
        vistos.add(cnj)
        tribunal, repasse = _primeiro_com_a_consulta(candidatos, roteamento)
        motivo = MOTIVO_SEM_CONSULTA if tribunal in roteamento.sem_consulta else None
        roteamento.pedidos.append(Pedido(numero, cnj, tribunal, motivo, repasse))
    return roteamento


def _primeiro_com_a_consulta(candidatos: tuple[str, ...], roteamento: Roteamento) -> tuple[str, str | None]:
    """O primeiro dos ``candidatos`` com a consulta, com o raspador aberto, e o seguinte; sem nenhum, o último."""
    for posicao, sigla in enumerate(candidatos):
        if sigla not in roteamento.raspadores and sigla not in roteamento.sem_consulta:
            _abrir_raspador(roteamento.fabrica, roteamento.metodo, sigla, roteamento)
        if sigla in roteamento.raspadores:
            return sigla, next(iter(candidatos[posicao + 1 :]), None)
    return candidatos[-1], None


def _numeros(processos: object, metodo: Metodo) -> list[object]:
    """Os números de ``processos`` na ordem, pela regra do ``id_cnj`` de toda consulta (a célula vazia, ``None``)."""
    lote = dataclasses.replace(
        IDS_CNJ_DO_LOTE,
        recusa=Recusa(f"jus.{metodo}(): 'processos' recebe um número CNJ ou uma coleção deles", coluna="id_cnj"),
    )
    return cast("list[object]", lote.validar(processos))


def _abrir_raspador(fabrica: Callable[[str], Any], metodo: Metodo, sigla: str, roteamento: Roteamento) -> None:
    """Guarda o raspador da sigla, ou o motivo de ela ficar sem consulta: sem raspador ou sem ``metodo``."""
    try:
        raspador = fabrica(sigla.lower())
    except ValueError:
        # A sigla bloqueada por captcha (TJAP, TJSE) tem o motivo em ``jus.scraper(sigla)``.
        roteamento.sem_consulta[sigla] = f"o juscraper não tem raspador do {sigla}"
        return
    consultar = getattr(raspador, metodo, None)
    # ``PADRAO_DA_CONSULTA`` lista só os métodos que consultam: o ``sem_cpopg`` e o ``cpopg`` do TJBA, que só
    # levantam, ficam fora dele (``tests/test_processos_varios_tribunais.py`` confere).
    # O ``vinculos`` só existe onde consulta, e já dá a mesma tabela em todos.
    if callable(consultar) and (metodo == "vinculos" or metodo in getattr(raspador, "PADRAO_DA_CONSULTA", {})):
        roteamento.raspadores[sigla] = raspador
        return
    roteamento.sem_consulta[sigla] = f"o juscraper não tem o {metodo} do {sigla}"
    fechar(raspador)


def _recusar_parametros_que_faltam(roteamento: Roteamento, parametros: dict[str, object]) -> None:
    """``ValueError`` com os tribunais cujo método não tem algum dos ``parametros``, antes de qualquer pedido."""
    metodo = roteamento.metodo
    aceitos = {
        sigla: inspect.signature(getattr(raspador, metodo)).parameters
        for sigla, raspador in roteamento.raspadores.items()
    }
    siglas, descricao = faltas(parametros, aceitos)
    if not siglas:
        return
    # O número diz outro tribunal: sem isto, quem procurasse na lista os do TRF6 não os acharia.
    desviados = [p for p in roteamento.pedidos if p.repasse and p.tribunal in siglas]
    dica = "".join(
        f" {p.numero} vai antes ao {p.tribunal}: para o parâmetro, use jus.scraper(\"{str(p.repasse).lower()}\")."
        for p in desviados[:3]
    )
    raise ValueError(
        f"{roteamento.rotulo}: parâmetro que o {metodo} de algum tribunal da lista não tem: {descricao}. "
        f"Tire o parâmetro ou os números desses tribunais; nenhum pedido foi feito.{dica}"
    )


def _avisar_sem_pedido(roteamento: Roteamento, onde_saem: str) -> None:
    """Um ``UserWarning`` com os números sem pedido: os inválidos e os de tribunal sem a consulta, com o motivo."""
    invalidos = [repr(p.numero) for p in roteamento.pedidos if p.motivo_falha == MOTIVO_ENTRADA_INVALIDA]
    partes = []
    if invalidos:
        partes.append(f"{len(invalidos)} inválido(s), {listar_com_resto(invalidos[:3], len(invalidos))}")
    for sigla, motivo in roteamento.sem_consulta.items():
        quantos = sum(p.tribunal == sigla for p in roteamento.pedidos)
        if quantos:  # nenhum, quando os números foram a outro tribunal que tem a consulta
            partes.append(f"{quantos} do {sigla} ({MOTIVO_SEM_CONSULTA}: {motivo})")
    if partes:
        avisar(
            f"{roteamento.rotulo}: números sem pedido: " + "; ".join(partes)
            + f". {onde_saem} o motivo em motivo_falha."
        )


def juntar(roteamento: Roteamento, resultados: list[Resultado]) -> Tabelas:
    """As tabelas de todos os tribunais, cada uma com ``tribunal`` na frente e as linhas na ordem dos pedidos.

    ``processos`` tem todo número pedido: o que o tribunal não devolveu (sem pedido, tribunal que
    falhou) entra só com o número e o motivo.
    """
    posicao = _posicoes(roteamento)
    por_tabela: dict[str, list[pd.DataFrame]] = {nome: [] for nome in COLUNAS_DAS_TABELAS}
    for sigla, resultado in resultados:
        # O parcial que não pôde ser lido vem vazio: os números do tribunal saem com o motivo da falha.
        saida: object = lido(roteamento.rotulo, resultado, dict)
        if isinstance(saida, dict) and not saida:
            continue
        for nome, do_tribunal in _padronizar(roteamento, sigla)(saida).items():
            padronizada = roteamento.so_dele(sigla, do_tribunal)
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


def juntar_vinculos(roteamento: Roteamento, resultados: list[Resultado]) -> pd.DataFrame:
    """A tabela do ``vinculos`` de todos os tribunais, com as linhas na ordem dos pedidos.

    Todo número pedido aparece: o que o tribunal não devolveu sai ``nao_informado`` com o motivo, e o do lote que
    parou num dos graus, com uma linha para esse grau.
    """
    posicao = _posicoes(roteamento)
    tabelas = []
    parados: dict[str, dict[str, str]] = {}
    fontes: dict[object, set[str]] = {}
    for sigla, resultado in resultados:
        if isinstance(resultado, ColetaParcialError):
            parados[sigla] = motivos_dos_graus_parados(resultado)
        saida = lido(roteamento.rotulo, resultado, pd.DataFrame)
        if saida.empty:
            continue
        saida = roteamento.so_dele(sigla, saida)
        tabelas.append(saida.assign(_ordem=saida["id_cnj"].map(posicao)))
        for id_cnj, fonte in zip(saida["id_cnj"], saida["fonte"], strict=True):
            fontes.setdefault(id_cnj, set()).add(fonte)
    faltam = [
        (ordem, linha)
        for ordem, pedido in enumerate(roteamento.pedidos)
        for linha in _linhas_que_faltam(
            pedido,
            fontes.get(_id_cnj(pedido), set()) if pedido.cnj else set(),
            parados.get(pedido.tribunal or "", {}),
            _motivo(roteamento, pedido),
        )
    ]
    tabelas.append(tabela_de_vinculos([linha for _, linha in faltam]).assign(_ordem=[ordem for ordem, _ in faltam]))
    # O 1º grau antes do 2º em cada número, também quando a linha de um deles é a do grau que parou.
    junta = juntar_com_colunas(tabelas, COLUNAS_VINCULOS).sort_values("fonte", kind="stable")
    return _na_ordem(junta, depois=len(roteamento.pedidos))


def _linhas_que_faltam(pedido: Pedido, lidas: set[str], parados: dict[str, str], motivo: str) -> list[dict[str, Any]]:
    """As linhas ``nao_informado`` de um número: a de cada grau que parou sem o ler ou, sem nenhuma, a do ``motivo``.

    ``lidas`` são as fontes que já têm linha dele; ``parados``, o motivo de cada grau que parou no tribunal.
    """
    consulta = {"id_cnj": _id_cnj(pedido), "tribunal": pedido.tribunal}
    faltam: dict[Any, str] = {fonte: do_grau for fonte, do_grau in parados.items() if fonte not in lidas}
    if not lidas and not faltam:
        faltam = {None: motivo}
    return [linha_sem_informacao({**consulta, "fonte": fonte}, do_grau) for fonte, do_grau in faltam.items()]


def _posicoes(roteamento: Roteamento) -> dict[object, int]:
    """A posição de cada número válido pedido, pelo ``id_cnj``: o número diz o tribunal."""
    return {_id_cnj(p): ordem for ordem, p in enumerate(roteamento.pedidos) if p.cnj}


def _motivo(roteamento: Roteamento, pedido: Pedido) -> str:
    """O motivo do número sem resposta: o de ficar sem pedido ou o da falha do tribunal dele."""
    return pedido.motivo_falha or roteamento.falhas.get(pedido.tribunal or "", MOTIVO_RESPOSTA_INESPERADA)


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
            COLUNA_MOTIVO_FALHA: _motivo(roteamento, pedido),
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
