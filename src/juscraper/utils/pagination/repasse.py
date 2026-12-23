"""O repasse do portal sem ordem estável: passadas extras pelas páginas de uma busca até somar o total informado.

O portal que repete um item e deixa outro de fora entrega, numa passada só, menos itens distintos que o total.
O laço de páginas (:func:`~juscraper.utils.pagination.baixar_paginas_pedidas`) e a divisão por data tiram os
repetidos e pedem as páginas de novo, até ``passadas`` vezes, guardando só os que faltam. Na pasta de
``retomada=``, as páginas da passada ``k`` ficam numeradas depois das da anterior (``k * n_pags + pagina``).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Generic, NamedTuple, TypeVar

from tqdm import tqdm

from ...common.avisos import avisar
from ...core.failures import descrever_erro
from .conferencia import SEM_IDENTIFICADOR, ConferenciaDePaginas, ItensDaPagina

if TYPE_CHECKING:
    from .retomada import PaginaGravada

_Pagina = TypeVar("_Pagina")


@dataclass(frozen=True)
class Repasse:
    """O repasse de :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`: até ``passadas`` passadas extras.

    Attributes:
        passadas: O máximo de passadas extras.
        lista: Lê a lista, mutável, dos itens de uma página.
        aviso: A classe do aviso de quando faltam itens depois das passadas.
    """

    passadas: int
    lista: Callable[[Any], list | None]
    aviso: type[Warning] = UserWarning


class TarefaDePagina(NamedTuple):
    """Uma página a pedir: a página, a passada (0 é a primeira), a conferência e o número que ela tem na pasta."""

    pagina: int
    passada: int
    conferencia: ConferenciaDePaginas
    numero: int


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
            if chave in SEM_IDENTIFICADOR:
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

    def encerra(self, passada: int, total: int) -> bool:
        """Se a ``passada`` extra não precisa vir: as anteriores somam o ``total`` ou :func:`esgotou_o_repasse`."""
        return self.distintas_ate(passada - 1) >= total or esgotou_o_repasse(self.ganhos(passada - 1))

    def a_fazer(self, total: int, maximo: int) -> Iterator[int]:
        """As passadas extras, de 1 a ``maximo``, enquanto não :meth:`encerra`.

        Cada passada se decide quando a anterior já foi feita e contada: quem consome registra as chaves dela
        antes de pedir a seguinte.
        """
        for passada in range(1, maximo + 1):
            if self.encerra(passada, total):
                return
            yield passada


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
        if registro.encerra(passada + 1, total):
            return False
    return False


def repassar(passadas: PassadasDoRepasse, total: int, maximo: int, passar: Callable[[int], None]) -> int:
    """Faz as passadas extras, ``passar(k)``, até ``total`` chaves, duas sem ganho ou ``maximo``; devolve quantas."""
    feitas = 0
    for passada in passadas.a_fazer(total, maximo):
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


@dataclass
class PlanoDeRepasse(Generic[_Pagina]):
    """As passadas extras do laço de páginas (``repasse``) numa busca inteira."""

    passadas: int
    n_pags: int
    total: int
    lista: Callable[[Any], list | None]
    aviso: type[Warning]
    conferencia: Callable[[], ConferenciaDePaginas]
    vistas: PassadasDoRepasse = field(default_factory=PassadasDoRepasse)
    em_curso: tuple[int, int] = (0, 0)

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

    def tarefas(self, gravadas: dict[int, PaginaGravada], tribunal: str) -> Iterator[TarefaDePagina]:
        """As páginas das passadas extras (``passada * n_pags + pagina`` na pasta), até haver ``total`` itens distintos.

        Quem consome vê, ao pedir a próxima, os itens da anterior já contados: o laço de páginas decide a passada
        seguinte pelo que a anterior trouxe.
        """
        feitas = 0
        for passada in self.vistas.a_fazer(self.total, self.passadas):
            feitas = passada
            faltam = [p for p in range(1, self.n_pags + 1) if passada * self.n_pags + p not in gravadas]
            conferencia = self.conferencia()
            descricao = f"Baixando páginas {tribunal} (passada {passada + 1})"
            with tqdm(faltam, desc=descricao, disable=len(faltam) <= 1) as barra:
                for pagina in barra:
                    self.em_curso = (passada, pagina)
                    yield TarefaDePagina(pagina, passada, conferencia, passada * self.n_pags + pagina)
        avisar_o_que_faltou(f"{tribunal}: a busca", self.total, self.vistas, feitas, self.aviso)

    def mensagem_da_falha(self, n_baixadas: int, exc: Exception) -> str:
        """O texto da coleta parcial quando a falha é numa passada extra: a primeira passada está inteira."""
        passada, pagina = self.em_curso
        return (
            f"a passada {passada + 1} pelas páginas parou na página {pagina} ({descrever_erro(exc)}). As "
            f"{n_baixadas} página(s) baixadas estão, já lidas, no atributo .resultado do erro, com todas as "
            "decisões da primeira passada; o portal não tem ordem estável, e as que faltam só vêm de passadas "
            "seguintes: repita a busca para recuperá-las."
        )
