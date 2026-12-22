"""O laço de páginas comum dos raspadores, com coleta parcial, conferência e retomada."""
from __future__ import annotations

from collections.abc import Callable, Generator, Iterable, Iterator, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any, Generic, NamedTuple, TypeVar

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
    retomada: Retomada | None,
    repassadas: int,
    paginas: Paginas | None,
    teto: int | None,
    gravadas: dict[int, PaginaGravada],
) -> bool:
    """``True`` se a busca inteira gravada ainda precisa de passada extra (``repasse``)."""
    if retomada is None or not repassadas or paginas is not None or retomada.totais is None:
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


def avisar_o_que_faltou(
    onde: str, total: int, passadas: PassadasDoRepasse, feitas: int, aviso: type[Warning]
) -> None:
    """Avisa, se faltam itens depois de ``feitas`` passadas extras, quantos distintos vieram do ``total`` informado.

    ``onde`` abre o aviso, com o tribunal: ``"TJBA: a busca"``.
    """
    if (distintas := passadas.distintas_ate(feitas)) < total:
        avisar(
            f"{onde} informou {total} resultados, e {feitas + 1} passada(s) pelas páginas trouxeram "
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


@dataclass(frozen=True, kw_only=True)
class OpcoesDoLaco(Generic[_Pagina]):
    """As opções de :func:`baixar_paginas_pedidas`; ``tribunal``, ``ler_parcial`` e ``sleep_time`` são obrigatórias.

    Attributes:
        tribunal: A sigla do tribunal, para as mensagens.
        ler_parcial: Lê a lista de páginas numa tabela; a coleta parcial e a pasta de ``retomada`` a usam.
        sleep_time: A pausa mínima entre pedidos, em segundos.
        teto: O teto de páginas do portal; recusa a página além dele e, com ``paginas=None``, avisa e corta nele.
        pagina_1: A página 1 já baixada por quem abriu a busca (não é pedida de novo).
        mensagem_parcial: O texto da ``ColetaParcialError`` no lugar do comum (páginas baixadas, total, erro).
        itens_da_pagina: Lê ``(n_itens, chaves)`` de uma página, ou ``None`` para a que não é de resultados;
            confere itens e repetição dentro do total.
        itens: O nome do que a busca lista, nas mensagens da conferência.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio.
        intervalo: O :class:`IntervaloEntrePedidos` de quem já pediu antes do laço; ``None`` abre um novo.
        repasse: O repasse do portal sem ordem estável (ver :func:`baixar_paginas_pedidas`).
    """

    tribunal: str
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame]
    sleep_time: float
    teto: int | None = None
    pagina_1: _Pagina | None = None
    mensagem_parcial: Callable[[list[int], int, Exception], str] | None = None
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None = None
    itens: str = "resultados"
    retomada: Retomada | None = None
    intervalo: IntervaloEntrePedidos | None = None
    repasse: Repasse | None = None


def baixar_paginas_pedidas(
    paginas: Paginas | None,
    buscar: Callable[[int], _Pagina],
    contagem: Contagem | Callable[[_Pagina], Contagem],
    opcoes: OpcoesDoLaco[_Pagina],
) -> list[_Pagina]:
    """Baixa as ``paginas`` (1-based) de uma busca: o laço de páginas comum dos raspadores.

    Com ``retomada``, grava cada página conferida no banco da pasta (como
    ``ler_parcial([pagina])``), pula as já gravadas e devolve ``[]``; sem ela,
    devolve as páginas na ordem pedida.

    As ``opcoes`` são as de :class:`OpcoesDoLaco`.

    Com ``repasse`` e ``paginas=None``, o portal sem ordem estável, que repete um item e deixa
    outro de fora, é compensado: a busca tira os itens repetidos (``itens_da_pagina``) das páginas e, se sobram
    menos itens distintos que o total, pede as páginas de novo, até ``passadas`` vezes, guardando só os que faltam.
    ``lista`` lê a lista mutável dos itens de uma página. Na pasta, as páginas da passada ``k`` ficam numeradas
    depois das da anterior (``k * n_pags + pagina``); a retomada continua da passada em curso.
    """
    tribunal, ler_parcial, teto, pagina_1 = opcoes.tribunal, opcoes.ler_parcial, opcoes.teto, opcoes.pagina_1
    itens_da_pagina, retomada, repasse = opcoes.itens_da_pagina, opcoes.retomada, opcoes.repasse
    _recusar_argumentos(paginas, contagem, pagina_1, teto, tribunal=tribunal)
    pedir = _espacado(buscar, _preparar_intervalo(opcoes.intervalo, pagina_1), opcoes.sleep_time)

    gravadas: dict[int, PaginaGravada] = {} if retomada is None else retomada.gravadas()
    previstas = None if retomada is None else _previstas(retomada, paginas, teto, tribunal=tribunal)
    repassadas = _passadas_extras(repasse, paginas, itens_da_pagina)
    completa = _completa(previstas, gravadas) and not _repasse_pendente(retomada, repassadas, paginas, teto, gravadas)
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
    itens = opcoes.itens
    conferencia = _nova_conferencia(tribunal, lida, n_pags, itens)
    _registrar_gravadas(conferencia, validas, gravadas)
    _conferir_pagina_1_fora_das_pedidas(conferencia, pagina_1, validas, itens_da_pagina, retomada)
    plano = _plano_do_repasse(
        repasse if repassadas else None, validas, lida, n_pags, lambda: _nova_conferencia(tribunal, lida, n_pags, itens)
    )
    laco = _Laco(validas, inicial, first, pedir, conferencia, itens_da_pagina, tribunal, plano)
    if retomada is None:
        msg = opcoes.mensagem_parcial or partial(mensagem_de_coleta_parcial, tribunal)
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
    with tqdm(restantes, desc=descricao, total=len(validas), initial=feitas, disable=descricao is None) as barra:
        yield from barra


class TarefaDePagina(NamedTuple):
    """Uma página a pedir: a página, a passada (0 é a primeira), a conferência e o número que ela tem na pasta."""

    pagina: int
    passada: int
    conferencia: ConferenciaDePaginas
    numero: int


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
    plano: _PlanoDeRepasse | None = None


def _executar_em_memoria(laco: _Laco[_Pagina], parcial: _Parcial[_Pagina]) -> list[_Pagina]:
    validas, inicial, itens_da_pagina, plano = laco.validas, laco.inicial, laco.itens_da_pagina, laco.plano
    if inicial in validas and itens_da_pagina is not None:
        laco.conferencia.conferir_itens(inicial, itens_da_pagina(laco.first))
    resultados: list[_Pagina] = []
    with _tarefas(laco, validas, {}) as tarefas:
        for posicao, tarefa in enumerate(tarefas):
            try:
                conteudo = _pagina_em_memoria(laco, tarefa)
            except Exception as exc:
                parcial.levantar(resultados, validas[posicao:] if tarefa.passada == 0 else [], exc, plano)
                raise
            resultados.append(conteudo)
    return resultados


def _tarefas(
    laco: _Laco[_Pagina], paginas: list[int], gravadas: dict[int, PaginaGravada]
) -> closing[Generator[TarefaDePagina, None, None]]:
    """As tarefas da primeira passada (``paginas``) e as das passadas extras, que se fecham na saída do ``with``.

    A falha de uma página sobe com o traceback preso às barras de progresso ainda abertas. Sem o ``with``, o coletor
    de lixo as solta depois, fora do lock do tqdm, enquanto o monitor dele pode estar percorrendo as barras.
    """

    def gerar() -> Generator[TarefaDePagina, None, None]:
        with tqdm(paginas, desc=f"Baixando páginas {laco.tribunal}", disable=len(paginas) <= 1) as barra:
            for pagina in barra:
                yield TarefaDePagina(pagina, 0, laco.conferencia, pagina)
        if laco.plano is not None:
            yield from laco.plano.tarefas(gravadas, laco.tribunal)

    return closing(gerar())


def _pagina_em_memoria(laco: _Laco[_Pagina], tarefa: TarefaDePagina) -> _Pagina:
    """Pede e confere a página (a inicial já está em ``first`` e conferida) e tira os itens que já vieram."""
    itens_da_pagina, plano = laco.itens_da_pagina, laco.plano
    primeira = tarefa.passada == 0 and tarefa.pagina == laco.inicial
    conteudo = laco.first if primeira else laco.pedir(tarefa.pagina)
    lidos = None if itens_da_pagina is None or (primeira and plano is None) else itens_da_pagina(conteudo)
    if itens_da_pagina is not None and not primeira:
        tarefa.conferencia.conferir_itens(tarefa.pagina, lidos)
    if plano is not None:
        plano.tirar_repetidos(conteudo, lidos)
    return conteudo


def _gravar_pagina(
    laco: _Laco[_Pagina],
    retomada: Retomada,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
    tarefa: TarefaDePagina,
    conteudo: _Pagina,
) -> None:
    itens_da_pagina = laco.itens_da_pagina
    lidos = None if itens_da_pagina is None else chaves_canonicas(itens_da_pagina(conteudo))
    if itens_da_pagina is not None:
        tarefa.conferencia.conferir_itens(tarefa.pagina, lidos)
    if laco.plano is not None:
        laco.plano.tirar_repetidos(conteudo, lidos)
    retomada.gravar(tarefa.numero, ler_parcial([conteudo]), lidos)


def _executar_na_retomada(
    laco: _Laco[_Pagina],
    gravadas: dict[int, PaginaGravada],
    retomada: Retomada,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
) -> None:
    plano = laco.plano
    faltam = [pagina for pagina in laco.validas if pagina not in gravadas]
    if plano is not None:
        plano.semear(gravadas)
    with _tarefas(laco, faltam, gravadas) as tarefas:
        for tarefa in tarefas:
            if tarefa.passada == 0 and tarefa.pagina == laco.inicial:
                conteudo = laco.first
            else:
                conteudo = _pedir_com_retomada(laco.pedir, tarefa.pagina, retomada, ler_parcial)
            try:
                _gravar_pagina(laco, retomada, ler_parcial, tarefa, conteudo)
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
    ) -> Iterator[TarefaDePagina]:
        """As páginas das passadas extras (``passada * n_pags + pagina`` na pasta), até haver ``total`` itens distintos.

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
            descricao = f"Baixando páginas {tribunal} (passada {passada + 1})"
            with tqdm(faltam, desc=descricao, disable=len(faltam) <= 1) as barra:
                for pagina in barra:
                    self.em_curso = (passada, pagina)
                    yield TarefaDePagina(pagina, passada, conferencia, passada * self.n_pags + pagina)
        avisar_o_que_faltou(f"{tribunal}: a busca", self.total, self.vistas, self.feitas, self.aviso)

    def mensagem_da_falha(self, n_baixadas: int, exc: Exception) -> str:
        """O texto da coleta parcial quando a falha é numa passada extra: a primeira passada está inteira."""
        passada, pagina = self.em_curso
        return (
            f"a passada {passada + 1} pelas páginas parou na página {pagina} ({descrever_erro(exc)}). As "
            f"{n_baixadas} página(s) baixadas estão, já lidas, no atributo .resultado do erro, com todas as "
            "decisões da primeira passada; o portal não tem ordem estável, e as que faltam só vêm de passadas "
            "seguintes: repita a busca para recuperá-las."
        )


def _plano_do_repasse(
    repasse: Repasse | None,
    validas: list[int],
    lida: Contagem,
    n_pags: int,
    nova_conferencia: Callable[[], ConferenciaDePaginas],
) -> _PlanoDeRepasse | None:
    """O repasse só vale na busca inteira, sem corte no teto, e com o total que o portal informa."""
    if repasse is None or not repasse.passadas or not lida.n_resultados or not n_pags:
        return None
    if n_pags != lida.n_pags or validas != list(range(1, n_pags + 1)):
        return None
    return _PlanoDeRepasse(repasse.passadas, n_pags, lida.n_resultados, repasse.lista, repasse.aviso, nova_conferencia)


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
        levantar_coleta_parcial(self.ler, baixadas, exc, lambda: texto or self.mensagem(faltando, len(baixadas), exc))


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
