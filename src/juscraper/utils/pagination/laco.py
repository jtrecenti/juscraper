"""O laço de páginas comum dos raspadores, com coleta parcial, conferência e retomada."""
from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from tqdm import tqdm

from ...core.avisos import avisar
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


@dataclass(frozen=True)
class Repasse:
    """O repasse de :func:`baixar_paginas_pedidas`: até ``passadas`` passadas extras pelas páginas da busca.

    Attributes:
        passadas: O máximo de passadas extras.
        lista: Lê a lista, mutável, dos itens de uma página.
        aviso: A classe do aviso de quando faltam itens depois das passadas.
    """

    passadas: int
    lista: Callable[[Any], list | None]
    aviso: type[Warning] = UserWarning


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


def _passadas_extras(
    repasse: Repasse | None, paginas: Paginas | None, itens_da_pagina: Callable[[Any], ItensDaPagina | None] | None
) -> int:
    """As passadas extras que valem: só na busca inteira, e com os itens da página para contar os distintos."""
    return repasse.passadas if repasse is not None and paginas is None and itens_da_pagina is not None else 0


def _repasse_pendente(
    retomada: Retomada, repassadas: int, paginas: Paginas | None, teto: int | None, gravadas: dict[int, PaginaGravada]
) -> bool:
    """``True`` se a busca inteira gravada ainda precisa de passada extra (``repasse``)."""
    if not repassadas or paginas is not None or retomada.totais is None:
        return False
    n_pags, total = retomada.totais
    if not total or not n_pags or (teto is not None and n_pags > teto):
        return False
    return repasse_pendente(gravadas, n_pags, total, repassadas)


def esgotou_o_repasse(ganhos: Sequence[int]) -> bool:
    """Se as duas últimas passadas extras não trouxeram item novo: o portal não serve o que falta.

    Uma só passada sem ganho pode ser acaso, quando falta pouco: cada passada pede as páginas de uma ordem sorteada.
    """
    return len(ganhos) >= 2 and ganhos[-1] == 0 and ganhos[-2] == 0


def repasse_pendente(gravadas: dict[int, PaginaGravada], n_pags: int, total: int, repassadas: int) -> bool:
    """Se falta passada extra: as páginas da passada ``k`` ficam gravadas de ``k * n_pags + 1`` a ``(k + 1) * n_pags``.

    A coleta está completa quando as chaves gravadas somam o ``total``, quando duas passadas extras seguidas não
    trouxeram chave nova (:func:`esgotou_o_repasse`) ou quando todas as ``repassadas`` passadas extras estão na pasta.
    """
    registro = PassadasDoRepasse()
    registro.semear(gravadas, n_pags)
    for passada in range(repassadas + 1):
        paginas = range(passada * n_pags + 1, (passada + 1) * n_pags + 1)
        if any(pagina not in gravadas for pagina in paginas):
            return True
        if registro.distintas_ate(passada) >= total or (passada and esgotou_o_repasse(registro.ganhos(passada))):
            return False
    return False


def repassar(passadas: PassadasDoRepasse, total: int, maximo: int, passar: Callable[[int], None]) -> int:
    """Faz as passadas extras, ``passar(k)``, até ``total`` chaves, duas sem ganho ou ``maximo``; devolve quantas."""
    feitas = 0
    for passada in range(1, maximo + 1):
        completa = passadas.distintas_ate(passada - 1) >= total
        if completa or esgotou_o_repasse(passadas.ganhos(passada - 1)):
            break
        passar(passada)
        feitas = passada
    return feitas


def avisar_o_que_faltou(  # noqa: PLR0913 - o onde, os totais e a classe do aviso
    tribunal: str, onde: str, total: int, distintas: int, feitas: int, aviso: type[Warning]
) -> None:
    """Avisa, se faltam itens depois de ``feitas`` passadas extras, quantos distintos vieram do ``total`` informado."""
    if distintas < total:
        avisar(
            f"{tribunal}: {onde} informou {total} resultados, e {feitas + 1} passada(s) pelas páginas trouxeram "
            f"{distintas} distintos. O portal não tem ordem estável, e o que faltou não veio em nenhuma passada: "
            "ficou de fora.",
            aviso,
        )


class PassadasDoRepasse:
    """As chaves já vistas numa busca e quantas cada passada pelas páginas (0 é a primeira) trouxe de novas."""

    def __init__(self) -> None:
        """Começa sem nenhuma chave vista."""
        self.vistas: set[Any] = set()
        self.novas: dict[int, int] = {}

    def registrar(self, passada: int, chaves: Iterable[Any]) -> list[bool]:
        """Conta as chaves que a ``passada`` viu pela primeira vez; ``False`` marca o item já visto (a repetida).

        ``None`` e ``""`` (item sem identificador) nunca contam como vistos nem como repetidos.
        """
        manter = []
        for chave in chaves:
            if chave in (None, ""):
                manter.append(True)
            elif chave in self.vistas:
                manter.append(False)
            else:
                self.vistas.add(chave)
                self.novas[passada] = self.novas.get(passada, 0) + 1
                manter.append(True)
        return manter

    def semear(self, gravadas: dict[int, PaginaGravada], n_pags: int) -> None:
        """Conta as chaves das páginas gravadas, em ordem de página, cada uma na passada que o número dela indica."""
        for numero in sorted(gravadas):
            self.registrar((numero - 1) // n_pags, gravadas[numero].chaves)

    def distintas_ate(self, passada: int) -> int:
        """Quantas chaves distintas as passadas de 0 a ``passada`` viram."""
        return sum(self.novas.get(k, 0) for k in range(passada + 1))

    def ganhos(self, ate: int) -> list[int]:
        """O que cada passada extra, de 1 a ``ate``, acrescentou às anteriores."""
        return [self.novas.get(passada, 0) for passada in range(1, ate + 1)]


def coleta_completa(
    retomada: Retomada | None, paginas: Paginas | None, teto: int | None, *, tribunal: str, repassadas: int = 0
) -> bool:
    """``True`` se os totais gravados na ``retomada`` indicam que nenhuma das ``paginas`` falta.

    O download que abre a busca antes do laço a confere antes de abri-la: com a pasta completa, volta sem pedir
    nada, como o laço comum faz sozinho (``pagina_1 is None``). Sem ``retomada``, ``False``. Com ``repassadas``,
    a busca inteira (``paginas=None``) só está completa depois das passadas de :func:`baixar_paginas_pedidas`
    (``repasse``).
    """
    if retomada is None:
        return False
    previstas = _previstas(retomada, paginas, teto, tribunal=tribunal, avisar_fora=False)
    gravadas = retomada.gravadas()
    return _completa(previstas, gravadas) and not _repasse_pendente(retomada, repassadas, paginas, teto, gravadas)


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


def baixar_paginas_pedidas(  # noqa: PLR0913 - laço comum com ganchos de página fixa, teto, parcial e retomada
    paginas: Paginas | None,
    buscar: Callable[[int], _Pagina],
    contagem: Contagem | Callable[[_Pagina], Contagem],
    *,
    tribunal: str,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
    sleep_time: float,
    teto: int | None = None,
    pagina_1: _Pagina | None = None,
    mensagem_parcial: Callable[[list[int], int, Exception], str] | None = None,
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None = None,
    itens: str = "resultados",
    retomada: Retomada | None = None,
    intervalo: IntervaloEntrePedidos | None = None,
    repasse: Repasse | None = None,
) -> list[_Pagina]:
    """Baixa as ``paginas`` (1-based) de uma busca: o laço de páginas comum dos raspadores.

    Com ``retomada``, grava cada página conferida no banco da pasta (como
    ``ler_parcial([pagina])``), pula as já gravadas e devolve ``[]``; sem ela,
    devolve as páginas na ordem pedida.

    Com ``repasse`` e ``paginas=None``, o portal sem ordem estável, que repete um item e deixa
    outro de fora, é compensado: a busca tira os itens repetidos (``itens_da_pagina``) das páginas e, se sobram
    menos itens distintos que o total, pede as páginas de novo, até ``passadas`` vezes, guardando só os que faltam.
    ``lista`` lê a lista mutável dos itens de uma página. Na pasta, as páginas da passada ``k`` ficam numeradas
    depois das da anterior (``k * n_pags + pagina``); a retomada continua da passada em curso.
    """
    _recusar_argumentos(paginas, contagem, pagina_1, teto, tribunal=tribunal)
    pedir = _espacado(buscar, _preparar_intervalo(intervalo, pagina_1), sleep_time)

    gravadas: dict[int, PaginaGravada] = {} if retomada is None else retomada.gravadas()
    previstas = None if retomada is None else _previstas(retomada, paginas, teto, tribunal=tribunal)
    repassadas = _passadas_extras(repasse, paginas, itens_da_pagina)
    completa = _completa(previstas, gravadas) and not (
        retomada is not None and _repasse_pendente(retomada, repassadas, paginas, teto, gravadas)
    )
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
    conferencia = _nova_conferencia(tribunal, lida, n_pags, itens)
    _registrar_gravadas(conferencia, validas, gravadas)
    _conferir_pagina_1_fora_das_pedidas(conferencia, pagina_1, validas, itens_da_pagina, retomada)
    plano = _plano_do_repasse(
        repasse, repassadas, validas, lida, n_pags, lambda: _nova_conferencia(tribunal, lida, n_pags, itens)
    )
    if retomada is None:
        msg = mensagem_parcial or partial(mensagem_de_coleta_parcial, tribunal)
        parcial = _Parcial(msg, ler_parcial, inicial, first)
        return _executar_em_memoria(
            validas, inicial, first, pedir, conferencia, itens_da_pagina, parcial, tribunal, plano
        )
    _executar_na_retomada(
        validas, gravadas, inicial, first, pedir, conferencia, itens_da_pagina, retomada, ler_parcial, tribunal, plano
    )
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


def _executar_em_memoria(  # noqa: PLR0913 - núcleo do laço em memória
    validas: list[int],
    inicial: int,
    first: _Pagina,
    pedir: Callable[[int], _Pagina],
    conferencia: ConferenciaDePaginas,
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None,
    parcial: _Parcial[_Pagina],
    tribunal: str,
    plano: _PlanoDeRepasse | None = None,
) -> list[_Pagina]:
    if inicial in validas and itens_da_pagina is not None:
        conferencia.conferir_itens(inicial, itens_da_pagina(first))
    resultados: list[_Pagina] = []
    barra = tqdm(validas, desc=f"Baixando páginas {tribunal}", disable=len(validas) <= 1)
    tarefas = itertools.chain(
        ((pagina, 0, conferencia) for pagina in barra), () if plano is None else plano.tarefas({}, tribunal)
    )
    for posicao, (pagina, passada, conferir) in enumerate(tarefas):
        try:
            conteudo = _pagina_em_memoria(pagina, passada, first, inicial, pedir, conferir, itens_da_pagina, plano)
        except Exception as exc:
            parcial.levantar(resultados, validas[posicao:] if passada == 0 else [], exc, plano)
            raise
        resultados.append(conteudo)
    return resultados


def _pagina_em_memoria(  # noqa: PLR0913 - a página, a passada e os ganchos de uma leitura
    pagina: int,
    passada: int,
    first: _Pagina,
    inicial: int,
    pedir: Callable[[int], _Pagina],
    conferencia: ConferenciaDePaginas,
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None,
    plano: _PlanoDeRepasse | None,
) -> _Pagina:
    """Pede e confere a página (a inicial já está em ``first`` e conferida) e tira os itens que já vieram."""
    primeira = passada == 0 and pagina == inicial
    conteudo = first if primeira else pedir(pagina)
    lidos = None if itens_da_pagina is None or (primeira and plano is None) else itens_da_pagina(conteudo)
    if itens_da_pagina is not None and not primeira:
        conferencia.conferir_itens(pagina, lidos)
    if plano is not None:
        plano.tirar_repetidos(conteudo, lidos)
    return conteudo


def _gravar_pagina(  # noqa: PLR0913 - a página, a conferência e o plano de uma gravação
    retomada: Retomada,
    numero: int,
    pagina: int,
    conteudo: _Pagina,
    conferencia: ConferenciaDePaginas,
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None,
    plano: _PlanoDeRepasse | None,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
) -> None:
    lidos = None if itens_da_pagina is None else chaves_canonicas(itens_da_pagina(conteudo))
    if itens_da_pagina is not None:
        conferencia.conferir_itens(pagina, lidos)
    if plano is not None:
        plano.tirar_repetidos(conteudo, lidos)
    retomada.gravar(numero, ler_parcial([conteudo]), lidos)


def _executar_na_retomada(  # noqa: PLR0913 - núcleo do laço na retomada
    validas: list[int],
    gravadas: dict[int, PaginaGravada],
    inicial: int,
    first: _Pagina,
    pedir: Callable[[int], _Pagina],
    conferencia: ConferenciaDePaginas,
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None,
    retomada: Retomada,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
    tribunal: str,
    plano: _PlanoDeRepasse | None = None,
) -> None:
    faltam = [pagina for pagina in validas if pagina not in gravadas]
    if plano is not None:
        plano.semear(gravadas)
    barra = tqdm(faltam, desc=f"Baixando páginas {tribunal}", disable=len(faltam) <= 1)
    tarefas = itertools.chain(
        ((pagina, pagina, 0, conferencia) for pagina in barra),
        () if plano is None else plano.tarefas_numeradas(gravadas, tribunal),
    )
    for numero, pagina, passada, conferir in tarefas:
        if passada == 0 and pagina == inicial:
            conteudo = first
        else:
            conteudo = _pedir_com_retomada(pedir, pagina, retomada, ler_parcial)
        try:
            _gravar_pagina(retomada, numero, pagina, conteudo, conferir, itens_da_pagina, plano, ler_parcial)
        except Exception as exc:
            retomada.levantar_parcial(exc, lambda: ler_parcial([]))
            raise


@dataclass
class _PlanoDeRepasse(Generic[_Pagina]):
    """As passadas extras de :func:`baixar_paginas_pedidas` (``repasse``) numa busca inteira."""

    passadas: int
    n_pags: int
    total: int
    lista: Callable[[Any], list | None]
    aviso: type[Warning]
    conferencia: Callable[[], ConferenciaDePaginas]
    vistas: PassadasDoRepasse = field(default_factory=PassadasDoRepasse)
    em_curso: tuple[int, int] = (0, 0)
    feitas: int = 0

    def semear(self, gravadas: dict[int, PaginaGravada]) -> None:
        """Conta as chaves das páginas que uma sessão anterior já gravou."""
        self.vistas.semear(gravadas, self.n_pags)

    def tirar_repetidos(self, conteudo: _Pagina, lidos: ItensDaPagina | None) -> None:
        """Retira da página os itens já vistos; ``lidos`` são os da página (canônicos, na retomada)."""
        if lidos is None:
            return
        manter = self.vistas.registrar(self.em_curso[0], lidos[1])
        if (itens := self.lista(conteudo)) is not None:
            itens[:] = [item for item, ok in zip(itens, manter, strict=True) if ok]

    def tarefas(
        self, gravadas: dict[int, PaginaGravada], tribunal: str
    ) -> Iterator[tuple[int, int, ConferenciaDePaginas]]:
        """``(pagina, passada, conferência)`` das passadas extras, até haver ``total`` itens distintos.

        Quem consome vê, ao pedir a próxima, os itens da anterior já contados: o laço de páginas decide a passada
        seguinte pelo que a anterior trouxe.
        """
        for passada in range(1, self.passadas + 1):
            completa = self.vistas.distintas_ate(passada - 1) >= self.total
            if completa or esgotou_o_repasse(self.vistas.ganhos(passada - 1)):
                break
            self.feitas = passada
            faltam = [p for p in range(1, self.n_pags + 1) if passada * self.n_pags + p not in gravadas]
            conferencia = self.conferencia()
            barra = tqdm(faltam, desc=f"Baixando páginas {tribunal} (passada {passada + 1})", disable=len(faltam) <= 1)
            for pagina in barra:
                self.em_curso = (passada, pagina)
                yield pagina, passada, conferencia
        avisar_o_que_faltou(
            tribunal, "a busca", self.total, self.vistas.distintas_ate(self.feitas), self.feitas, self.aviso
        )

    def mensagem_da_falha(self, n_baixadas: int, exc: Exception) -> str:
        """O texto da coleta parcial quando a falha é numa passada extra: a primeira passada está inteira."""
        passada, pagina = self.em_curso
        return (
            f"a passada {passada + 1} pelas páginas parou na página {pagina} ({descrever_erro(exc)}). As "
            f"{n_baixadas} página(s) baixadas estão, já lidas, no atributo .resultado do erro, com todas as "
            "decisões da primeira passada; o portal não tem ordem estável, e as que faltam só vêm de passadas "
            "seguintes: repita a busca para recuperá-las."
        )

    def tarefas_numeradas(
        self, gravadas: dict[int, PaginaGravada], tribunal: str
    ) -> Iterator[tuple[int, int, int, ConferenciaDePaginas]]:
        """:meth:`tarefas` com o número da página na pasta (``passada * n_pags + pagina``)."""
        for pagina, passada, conferencia in self.tarefas(gravadas, tribunal):
            yield passada * self.n_pags + pagina, pagina, passada, conferencia


def _plano_do_repasse(  # noqa: PLR0913 - o plano pede a seleção, a contagem e a conferência de cada passada
    repasse: Repasse | None,
    repassadas: int,
    validas: list[int],
    lida: Contagem,
    n_pags: int,
    nova_conferencia: Callable[[], ConferenciaDePaginas],
) -> _PlanoDeRepasse | None:
    """O repasse só vale na busca inteira, sem corte no teto, e com o total que o portal informa."""
    if repasse is None or not repassadas or not lida.n_resultados or not n_pags:
        return None
    if n_pags != lida.n_pags or validas != list(range(1, n_pags + 1)):
        return None
    return _PlanoDeRepasse(repassadas, n_pags, lida.n_resultados, repasse.lista, repasse.aviso, nova_conferencia)


@dataclass(frozen=True)
class _Parcial(Generic[_Pagina]):
    """A coleta parcial em memória de :func:`baixar_paginas_pedidas`."""

    mensagem: Callable[[list[int], int, Exception], str]
    ler: Callable[[list[_Pagina]], pd.DataFrame]
    inicial: int
    first: _Pagina

    def levantar(
        self, resultados: list[_Pagina], restantes: list[int], exc: Exception, plano: _PlanoDeRepasse | None = None
    ) -> None:
        baixadas = [*resultados, self.first] if self.inicial in restantes else resultados
        faltando = [pagina for pagina in restantes if pagina != self.inicial]
        texto = plano.mensagem_da_falha(len(baixadas), exc) if plano is not None and not restantes else None
        levantar_coleta_parcial(
            self.ler, baixadas, exc, lambda: texto or self.mensagem(faltando, len(baixadas), exc)
        )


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
