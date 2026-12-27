"""A contagem do ``count_only=True``: o total que o portal informa, e o quanto ele vale como previsão da coleta.

O ``cjsg``/``cjpg`` público abre a contagem (:func:`contar_antes`), e o download do tribunal corre como sempre, até a
página 1: o laço de páginas e a divisão por data entregam o total com :func:`anotar_total` e param ali
(:func:`contando`). O tribunal cujo total não é o de linhas da coleta completa diz por quê com :func:`ressalvar`, sem
efeito fora da contagem.
"""
from __future__ import annotations

import functools
import inspect
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Literal

from .avisos import avisar
from .exceptions import ContagemInexataWarning

Limite = Literal["exato", "minimo", "maximo", "aproximado"]
"""O que o total diz das linhas que a coleta completa traria: tantas, ao menos, no máximo ou em torno de tantas."""


class TotalDeResultados(int):
    """O total de uma busca com ``count_only=True``: um ``int`` que diz também o quanto vale.

    Attributes:
        limite: ``"exato"``, ``"minimo"`` (a coleta completa traz ao menos isso), ``"maximo"`` (traz isso ou menos) ou
            ``"aproximado"``.
        ressalva: Por que o total não é exato; vazia no exato.
    """

    limite: Limite
    ressalva: str

    def __new__(cls, total: int, limite: Limite = "exato", ressalva: str = "") -> TotalDeResultados:
        """O ``total`` com o ``limite`` dele; o total zero é sempre exato."""
        novo = super().__new__(cls, total)
        novo.limite = limite if total else "exato"
        novo.ressalva = ressalva if total else ""
        return novo

    def __reduce__(self) -> tuple[Any, ...]:
        """Leva ``limite`` e ``ressalva`` ao ``pickle`` e ao ``copy``."""
        return type(self), (int(self), self.limite, self.ressalva)


def somar_totais(
    totais: Iterable[TotalDeResultados], da_pesquisa: Iterable[tuple[Limite, str]] = ()
) -> TotalDeResultados:
    """A soma das contagens de uma pesquisa feita em várias buscas, com as ressalvas delas e as ``da_pesquisa``."""
    totais = list(totais)
    inexatos = [(total.limite, total.ressalva) for total in totais if total.limite != "exato"] + list(da_pesquisa)
    limites = {limite for limite, _ in inexatos}
    limite: Limite = "exato" if not limites else limites.pop() if len(limites) == 1 else "aproximado"
    return TotalDeResultados(sum(totais), limite, " ".join(dict.fromkeys(texto for _, texto in inexatos)))


@dataclass
class _Contagem:
    totais: list[TotalDeResultados] = field(default_factory=list)
    ressalvas: list[tuple[Limite, str]] = field(default_factory=list)


_ABERTA: ContextVar[_Contagem | None] = ContextVar("contagem_do_count_only", default=None)


def contando() -> bool:
    """Se o download corre só para contar (``count_only=True``): lido o total da página 1, não há o que baixar."""
    return _ABERTA.get() is not None


def tamanho_da_pagina(tamanho: int, menor: int = 1) -> int:
    """O tamanho da página a pedir: ``tamanho`` ou, na contagem, o ``menor`` que o portal aceita.

    O total vem igual na página de qualquer tamanho, e a página cheia de alguns portais passa de 10 MB.
    """
    return min(tamanho, menor) if contando() else tamanho


def anotar_total(total: int, limite: Limite = "exato", ressalva: str = "") -> None:
    """Entrega o total de uma busca à contagem aberta; os de várias buscas da mesma pesquisa são somados."""
    if (contagem := _ABERTA.get()) is not None:
        contagem.totais.append(TotalDeResultados(total, limite, ressalva))


def ressalvar(limite: Limite, ressalva: str) -> None:
    """Diz que o total desta pesquisa não é o de linhas da coleta completa, e por quê; sem efeito fora da contagem."""
    if (contagem := _ABERTA.get()) is not None:
        contagem.ressalvas.append((limite, ressalva))


@contextmanager
def _aberta() -> Iterator[_Contagem]:
    contagem = _Contagem()
    ficha = _ABERTA.set(contagem)
    try:
        yield contagem
    finally:
        _ABERTA.reset(ficha)


def contar_antes(rotulo: str, baixar: Callable[[], object]) -> TotalDeResultados:
    """Corre ``baixar`` só para contar, soma os totais e avisa se a soma não é exata.

    Raises:
        RuntimeError: O download terminou sem ler total nenhum: erro do raspador, e não busca vazia.
    """
    with _aberta() as contagem:
        baixar()
    if not contagem.totais:
        raise RuntimeError(f"{rotulo}: a busca terminou sem ler o total de resultados.")
    return avisar_se_inexato(rotulo, somar_totais(contagem.totais, contagem.ressalvas))


_O_QUE_DIZ: dict[Limite, str] = {
    "minimo": "a coleta completa traz ao menos isso",
    "maximo": "a coleta completa traz isso ou menos",
    "aproximado": "a coleta completa traz um número próximo",
}


def avisar_se_inexato(rotulo: str, total: TotalDeResultados) -> TotalDeResultados:
    """Devolve o ``total``, com um :class:`ContagemInexataWarning` se ele não é exato."""
    if total.limite != "exato":
        avisar(
            f"{rotulo}: o total de {total} não é exato ({_O_QUE_DIZ[total.limite]}). {total.ressalva}",
            ContagemInexataWarning,
        )
    return total


def avisar_dos_ignorados(**argumentos: object) -> None:
    """``UserWarning`` com os argumentos informados que o ``count_only=True`` não usa (``paginas`` e ``retomada``)."""
    if ignorados := [nome for nome, valor in argumentos.items() if valor is not None]:
        verbo = "são ignorados" if len(ignorados) > 1 else "é ignorado"
        avisar(f"{' e '.join(ignorados)} {verbo} com count_only=True: a contagem só lê o total na primeira página.")


def com_count_only(metodo: Callable[..., Any]) -> Callable[..., Any]:
    """Dá ``count_only=True`` ao ``cjsg`` ou ``cjpg`` público, pelo ``<metodo>_download`` do mesmo raspador.

    Com a opção, o download corre com ``paginas=1`` até o total ser lido, e o método devolve o
    :class:`TotalDeResultados`. Sem ela, nada muda. A opção segue até o schema, que recusa o valor que não é ``bool``.
    """
    nome, assinatura = metodo.__name__, inspect.signature(metodo)

    @functools.wraps(metodo)
    def publico(self: object, *args: object, **kwargs: object) -> object:
        if not kwargs.get("count_only", False):
            return metodo(self, *args, **kwargs)
        retomada = kwargs.pop("retomada", None)
        chamada = assinatura.bind(self, *args, **kwargs)
        avisar_dos_ignorados(paginas=chamada.arguments.get("paginas"), retomada=retomada)
        chamada.arguments["paginas"] = 1
        baixar = functools.partial(getattr(self, f"{nome}_download"), *chamada.args[1:], **chamada.kwargs)
        return contar_antes(f"{type(self).__name__}.{nome}(count_only=True)", baixar)

    return publico
