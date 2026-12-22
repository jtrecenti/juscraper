"""O laço de páginas comum dos raspadores, com coleta parcial, conferência e retomada."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Generic, Required, TypedDict, TypeVar, Unpack

from tqdm import tqdm

from ...core.avisos import avisar
from ...core.base import conferir_opcoes
from ...core.exceptions import ColetaParcialError
from ...core.failures import descrever_erro, falha_propaga, repetir_resolve
from ...core.intervalo import IntervaloEntrePedidos
from .chaves import chaves_canonicas
from .conferencia import ConferenciaDePaginas, ItensDaPagina
from .contagem import Contagem
from .selecao import Paginas, descrever_paginas, menor_pagina, paginas_no_intervalo
from .teto import limitar_ao_teto, recusar_alem_do_teto

if TYPE_CHECKING:
    import pandas as pd

    from .retomada import PaginaGravada, Retomada

_Pagina = TypeVar("_Pagina")


def mensagem_de_coleta_parcial(tribunal: str, faltando: Sequence[int], n_baixadas: int, exc: Exception) -> str:
    """Texto padrão do ``ColetaParcialError`` de :func:`baixar_paginas_pedidas`."""
    return (
        f"{tribunal}: a página {faltando[0]} falhou ({descrever_erro(exc)}), e a busca parou. "
        f"As {n_baixadas} página(s) baixadas antes estão, já lidas, no atributo .resultado do erro; "
        f"faltam as páginas {descrever_paginas(faltando)}, que podem ser pedidas de novo com paginas=."
    )


def _espacado(
    buscar: Callable[[int], _Pagina], intervalo: IntervaloEntrePedidos, sleep_time: float
) -> Callable[[int], _Pagina]:
    def pedir(pagina: int) -> _Pagina:
        with intervalo.pedido(sleep_time):
            return buscar(pagina)

    return pedir


def _recusar_argumentos(
    paginas: Paginas | None, contagem: object, pagina_1: object, teto: int | None, *, tribunal: str
) -> None:
    if isinstance(contagem, Contagem) and pagina_1 is None:
        raise TypeError("baixar_paginas_pedidas: a Contagem já lida exige 'pagina_1', a página em que foi lida.")
    if teto is not None:
        recusar_alem_do_teto(paginas, teto, tribunal=tribunal)


def _ler_contagem(contagem: Contagem | Callable[[_Pagina], Contagem], first: _Pagina) -> Contagem:
    return contagem if isinstance(contagem, Contagem) else contagem(first)


def _nova_conferencia(tribunal: str, lida: Contagem, n_pags: int, itens: str) -> ConferenciaDePaginas:
    return ConferenciaDePaginas(
        tribunal,
        n_pags=n_pags,
        n_resultados=lida.n_resultados,
        itens=itens,
        resultados_por_pagina=lida.resultados_por_pagina,
    )


def _previstas(
    retomada: Retomada, paginas: Paginas | None, teto: int | None, *, tribunal: str, avisar_fora: bool = True
) -> tuple[int, list[int]] | None:
    if retomada.totais is None:
        return None
    n_pags = retomada.totais[0]
    if teto is not None:
        n_pags = min(n_pags, teto)
    return n_pags, paginas_no_intervalo(paginas, n_pags, tribunal=tribunal, avisar=avisar_fora)


def _completa(previstas: tuple[int, list[int]] | None, gravadas: dict[int, PaginaGravada]) -> bool:
    return previstas is not None and all(pagina in gravadas for pagina in previstas[1])


def coleta_completa(retomada: Retomada | None, paginas: Paginas | None, teto: int | None, *, tribunal: str) -> bool:
    """``True`` se os totais gravados na ``retomada`` indicam que nenhuma das ``paginas`` falta.

    O download que abre a busca antes do laço a confere antes de abri-la: com a pasta completa, volta sem pedir
    nada, como o laço comum faz sozinho (``pagina_1 is None``). Sem ``retomada``, ``False``.
    """
    if retomada is None:
        return False
    previstas = _previstas(retomada, paginas, teto, tribunal=tribunal, avisar_fora=False)
    return _completa(previstas, retomada.gravadas())


def _avisar_da_completa(retomada: Retomada, lida: Contagem) -> None:
    texto = retomada.mudanca_de_total(lida.n_pags, lida.n_resultados)
    if texto is not None:
        avisar(
            f"{texto} A coleta em {retomada.pasta} está completa e fica como a sessão que a concluiu; "
            "para a busca de agora, use outra pasta."
        )


def _pedir_com_retomada(
    pedir: Callable[[int], _Pagina],
    pagina: int,
    retomada: Retomada | None,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
) -> _Pagina:
    try:
        return pedir(pagina)
    except Exception as exc:
        if retomada is not None:
            retomada.levantar_parcial(exc, lambda: ler_parcial([]))
        raise


def _registrar_gravadas(
    conferencia: ConferenciaDePaginas, validas: list[int], gravadas: dict[int, PaginaGravada]
) -> None:
    for pagina in validas:
        if pagina in gravadas:
            conferencia.registrar(pagina, gravadas[pagina].chaves)


def _preparar_intervalo(intervalo: IntervaloEntrePedidos | None, pagina_1: object) -> IntervaloEntrePedidos:
    if intervalo is not None:
        return intervalo
    novo = IntervaloEntrePedidos()
    if pagina_1 is not None:
        novo.marcar_pedido()
    return novo


def _paginas_validas(
    paginas: Paginas | None,
    n_pags: int,
    previstas: tuple[int, list[int]] | None,
    *,
    tribunal: str,
    retomada: Retomada | None,
) -> list[int]:
    if previstas is not None and previstas[0] == n_pags:
        validas = previstas[1]
    else:
        validas = paginas_no_intervalo(paginas, n_pags, tribunal=tribunal)
    if retomada is not None:
        retomada.ordenar(validas)
    return validas


def _conferir_pagina_1_fora_das_pedidas(
    conferencia: ConferenciaDePaginas,
    pagina_1: _Pagina | None,
    validas: list[int],
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None,
    retomada: Retomada | None,
) -> None:
    if pagina_1 is None or 1 in validas or itens_da_pagina is None:
        return
    lidos = itens_da_pagina(pagina_1)
    conferencia.conferir_itens(1, chaves_canonicas(lidos) if retomada is not None else lidos)


class OpcoesDoLaco(TypedDict, Generic[_Pagina], total=False):
    """As opções por palavra-chave de :func:`baixar_paginas_pedidas`.

    ``tribunal``, ``ler_parcial`` e ``sleep_time`` são obrigatórios; as demais têm o padrão indicado.
    """

    tribunal: Required[str]
    ler_parcial: Required[Callable[[list[_Pagina]], pd.DataFrame]]
    sleep_time: Required[float]
    teto: int | None
    pagina_1: _Pagina | None
    mensagem_parcial: Callable[[list[int], int, Exception], str] | None
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None
    itens: str
    retomada: Retomada | None
    intervalo: IntervaloEntrePedidos | None


def baixar_paginas_pedidas(
    paginas: Paginas | None,
    buscar: Callable[[int], _Pagina],
    contagem: Contagem | Callable[[_Pagina], Contagem],
    **opcoes: Unpack[OpcoesDoLaco[_Pagina]],
) -> list[_Pagina]:
    """Baixa as ``paginas`` (1-based) de uma busca: o laço de páginas comum dos raspadores.

    Com ``retomada``, grava cada página conferida no banco da pasta (como
    ``ler_parcial([pagina])``), pula as já gravadas e devolve ``[]``; sem ela,
    devolve as páginas na ordem pedida.

    As opções vão por palavra-chave, as de :class:`OpcoesDoLaco`: ``tribunal``, ``ler_parcial`` e
    ``sleep_time`` (obrigatórias), e ``teto``, ``pagina_1``, ``mensagem_parcial``, ``itens_da_pagina``, ``itens``
    (``"resultados"``), ``retomada`` e ``intervalo``.
    """
    conferir_opcoes("baixar_paginas_pedidas", opcoes, OpcoesDoLaco)
    tribunal = opcoes["tribunal"]
    ler_parcial = opcoes["ler_parcial"]
    teto = opcoes.get("teto")
    pagina_1 = opcoes.get("pagina_1")
    itens_da_pagina = opcoes.get("itens_da_pagina")
    retomada = opcoes.get("retomada")
    _recusar_argumentos(paginas, contagem, pagina_1, teto, tribunal=tribunal)
    pedir = _espacado(buscar, _preparar_intervalo(opcoes.get("intervalo"), pagina_1), opcoes["sleep_time"])

    gravadas: dict[int, PaginaGravada] = {} if retomada is None else retomada.gravadas()
    previstas = None if retomada is None else _previstas(retomada, paginas, teto, tribunal=tribunal)
    completa = _completa(previstas, gravadas)
    if completa and pagina_1 is None:
        return []

    inicial = 1 if pagina_1 is not None else menor_pagina(paginas)
    first = pagina_1 if pagina_1 is not None else _pedir_com_retomada(pedir, inicial, retomada, ler_parcial)
    lida = _ler_contagem(contagem, first)
    if completa and retomada is not None:
        _avisar_da_completa(retomada, lida)
        return []

    if retomada is not None:
        retomada.observar(lida.n_pags, lida.n_resultados)
        gravadas = retomada.gravadas()

    n_pags = lida.n_pags if teto is None else limitar_ao_teto(paginas, lida.n_pags, teto, tribunal=tribunal)
    validas = _paginas_validas(paginas, n_pags, previstas, tribunal=tribunal, retomada=retomada)
    conferencia = _nova_conferencia(tribunal, lida, n_pags, opcoes.get("itens", "resultados"))
    _registrar_gravadas(conferencia, validas, gravadas)
    _conferir_pagina_1_fora_das_pedidas(conferencia, pagina_1, validas, itens_da_pagina, retomada)
    laco = _Laco(validas, inicial, first, pedir, conferencia, itens_da_pagina, tribunal)
    if retomada is None:
        msg = opcoes.get("mensagem_parcial") or partial(mensagem_de_coleta_parcial, tribunal)
        return _executar_em_memoria(laco, _Parcial(msg, ler_parcial, inicial, first))
    _executar_na_retomada(laco, gravadas, retomada, ler_parcial)
    return []


def paginas_restantes(
    validas: list[int], inicial: int, *, descricao: str | None,
) -> Iterator[int]:
    """Páginas do download em arquivos depois da inicial, na ordem pedida e com progresso opcional.

    O eSAJ sempre abre a página 1, mesmo fora da seleção. O Falcão abre
    a menor pedida. Nos dois casos ela já foi tratada antes do laço.
    """
    feitas = int(inicial in validas)
    if feitas == len(validas):
        return
    restantes = (pagina for pagina in validas if pagina != inicial)
    yield from tqdm(restantes, desc=descricao, total=len(validas), initial=feitas, disable=descricao is None)


@dataclass(frozen=True)
class _Laco(Generic[_Pagina]):
    """O que o laço de :func:`baixar_paginas_pedidas` percorre: as páginas válidas e como pedir e conferir cada uma."""

    validas: list[int]
    inicial: int
    first: _Pagina
    pedir: Callable[[int], _Pagina]
    conferencia: ConferenciaDePaginas
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None
    tribunal: str


def _executar_em_memoria(laco: _Laco[_Pagina], parcial: _Parcial[_Pagina]) -> list[_Pagina]:
    validas, inicial, itens_da_pagina = laco.validas, laco.inicial, laco.itens_da_pagina
    if inicial in validas and itens_da_pagina is not None:
        laco.conferencia.conferir_itens(inicial, itens_da_pagina(laco.first))
    resultados: list[_Pagina] = []
    barra = tqdm(validas, desc=f"Baixando páginas {laco.tribunal}", disable=len(validas) <= 1)
    for posicao, pagina in enumerate(barra):
        if pagina == inicial:
            resultados.append(laco.first)
            continue
        try:
            conteudo = laco.pedir(pagina)
            if itens_da_pagina is not None:
                laco.conferencia.conferir_itens(pagina, itens_da_pagina(conteudo))
        except Exception as exc:
            parcial.levantar(resultados, validas[posicao:], exc)
            raise
        resultados.append(conteudo)
    return resultados


def _executar_na_retomada(
    laco: _Laco[_Pagina],
    gravadas: dict[int, PaginaGravada],
    retomada: Retomada,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
) -> None:
    itens_da_pagina = laco.itens_da_pagina
    faltam = [pagina for pagina in laco.validas if pagina not in gravadas]
    for pagina in tqdm(faltam, desc=f"Baixando páginas {laco.tribunal}", disable=len(faltam) <= 1):
        if pagina == laco.inicial:
            conteudo = laco.first
        else:
            conteudo = _pedir_com_retomada(laco.pedir, pagina, retomada, ler_parcial)
        try:
            lidos = None if itens_da_pagina is None else chaves_canonicas(itens_da_pagina(conteudo))
            if itens_da_pagina is not None:
                laco.conferencia.conferir_itens(pagina, lidos)
            retomada.gravar(pagina, ler_parcial([conteudo]), lidos)
        except Exception as exc:
            retomada.levantar_parcial(exc, lambda: ler_parcial([]))
            raise


@dataclass(frozen=True)
class _Parcial(Generic[_Pagina]):
    """A coleta parcial em memória de :func:`baixar_paginas_pedidas`."""

    mensagem: Callable[[list[int], int, Exception], str]
    ler: Callable[[list[_Pagina]], pd.DataFrame]
    inicial: int
    first: _Pagina

    def levantar(self, resultados: list[_Pagina], restantes: list[int], exc: Exception) -> None:
        baixadas = [*resultados, self.first] if self.inicial in restantes else resultados
        faltando = [pagina for pagina in restantes if pagina != self.inicial]
        levantar_coleta_parcial(self.ler, baixadas, exc, lambda: self.mensagem(faltando, len(baixadas), exc))


def nota_das_paginas_nao_lidas(n_paginas: int, erro_de_leitura: Exception, quais: str = "baixadas antes") -> str:
    """Nota anexada à falha que sobe quando páginas já baixadas não puderam ser lidas."""
    return (
        f"As {n_paginas} página(s) {quais} não puderam ser lidas ({descrever_erro(erro_de_leitura)}); "
        f"essas {n_paginas} página(s) não entram no resultado."
    )


def levantar_coleta_parcial(
    ler: Callable[[list[_Pagina]], pd.DataFrame],
    baixadas: list[_Pagina],
    exc: Exception,
    mensagem: Callable[[], str],
    falhas: Sequence[tuple[str | None, str | None, Exception]] = (),
) -> None:
    """Levanta ``ColetaParcialError`` com ``ler(baixadas)`` se houver páginas e ``repetir_resolve(exc)``."""
    if not baixadas or not repetir_resolve(exc):
        return
    resultado = ler_as_baixadas(ler, baixadas, exc)
    if resultado is None:
        return
    raise ColetaParcialError(mensagem(), resultado=resultado, falhas=list(falhas) or [(None, None, exc)]) from exc


def ler_as_baixadas(
    ler: Callable[[list[_Pagina]], pd.DataFrame],
    baixadas: list[_Pagina],
    exc: Exception,
    quais: str = "baixadas antes",
    contexto: str = "",
) -> pd.DataFrame | None:
    """Lê ``baixadas`` para o parcial; falha que propaga sobe, outra vira nota em ``exc``."""
    try:
        return ler(baixadas)
    except Exception as erro_de_leitura:
        if falha_propaga(erro_de_leitura):
            raise
        exc.add_note(f"{contexto}{nota_das_paginas_nao_lidas(len(baixadas), erro_de_leitura, quais)}")
        return None
