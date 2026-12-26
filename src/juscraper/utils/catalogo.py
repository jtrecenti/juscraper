"""Os filtros pelo nome conferidos nas listas de opções que o portal publica, antes da busca."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import TypeVar

from juscraper.common.avisos import avisar
from juscraper.common.opcoes import CatalogosLidos, Opcao, Opcoes
from juscraper.core.exceptions import PaginaInesperadaError

_V = TypeVar("_V")

_DICA = "O portal compara o valor exato e responde zero, sem erro, para valor que não está nela."


@dataclass(frozen=True)
class NomesConferidos:
    """O que cada filtro pelo nome manda ao portal.

    Attributes:
        nomes: O filtro e os nomes dele, como o portal os escreve. É um só onde o portal aceita um; onde aceita
            vários, vão as grafias da lista e, se ela é incompleta, também o nome digitado, que pode ser outra.
        avisos: Os nomes que não estão numa lista incompleta, com o aviso da busca que der zero.
    """

    nomes: Mapping[str, list[str]]
    avisos: tuple[str, ...] = ()

    def avisar_se_vazia(self, n_resultados: int | None) -> None:
        """Avisa dos nomes fora da lista quando a busca inteira deu zero."""
        if n_resultados == 0:
            for aviso in self.avisos:
                avisar(aviso)


def opcoes_do_portal(
    nomes: Iterable[str], *, rotulo: str, filtro: str, onde: str, completa: bool = True
) -> Opcoes[str]:
    """As opções de ``filtro``, com o nome como o portal o escreve no papel do valor."""
    opcoes = [Opcao(nome, nome) for nome in dict.fromkeys(nomes) if nome.strip()]
    return Opcoes(opcoes, rotulo=rotulo, filtro=filtro, onde=onde, completa=completa, dica=_DICA)


def ler_lista(
    catalogos: CatalogosLidos, conjunto: str, filtro: str, ler: Callable[[], Mapping[str, Opcoes[_V]]]
) -> Opcoes[_V]:
    """A lista de ``filtro``, da instância do raspador ou, na primeira vez, de ``ler()``, que traz as do ``conjunto``.

    Raises:
        PaginaInesperadaError: A lista veio sem nome nenhum: a resposta é outra, e não a das opções.
    """
    opcoes = catalogos.ler_do_conjunto(conjunto, filtro, ler)
    if not opcoes.opcoes:
        raise PaginaInesperadaError(
            f"{opcoes.rotulo}: a lista de opções de {filtro} ({opcoes.onde}) veio vazia.",
            tribunal=opcoes.rotulo.split(maxsplit=1)[0],
            etapa=f"lista de {filtro}",
        )
    return opcoes


def ler_lista_avulsa(catalogos: CatalogosLidos, filtro: str, ler: Callable[[], Opcoes[_V]]) -> Opcoes[_V]:
    """A :func:`ler_lista` do portal que manda a lista de cada filtro numa resposta só dela, a que ``ler()`` devolve."""
    return ler_lista(catalogos, filtro, filtro, lambda: {filtro: ler()})


def conferir_nomes(
    valores: Mapping[str, str | None], opcoes_de: Callable[[str], Opcoes[str]], *, varios: bool
) -> NomesConferidos:
    """Leva cada filtro de ``valores`` ao nome da lista de ``opcoes_de(filtro)``, que só é lida se ele veio.

    Args:
        valores: O nome digitado em cada filtro; ``None`` ou em branco fica de fora.
        opcoes_de: A lista de opções do filtro.
        varios: O portal aceita vários nomes por filtro: as opções que só diferem por acento, caixa ou espaço vão
            juntas, salvo quando o nome é exatamente o de uma.

    Raises:
        ValueError: O nome fora de uma lista completa, com os mais parecidos, ou, sem ``varios``, que casa com mais
            de uma opção e não é exatamente o nome de uma.
    """
    nomes: dict[str, list[str]] = {}
    avisos = []
    for filtro, valor in valores.items():
        if not valor or not valor.strip():
            continue
        opcoes = opcoes_de(filtro)
        da_lista = opcoes.grafias(valor) if varios else []
        if opcoes.completa:
            nomes[filtro] = da_lista or [opcoes.valor(valor)]
            continue
        nomes[filtro] = list(dict.fromkeys((valor, *da_lista)))
        if not da_lista:
            avisos.append(opcoes.aviso_de_busca_vazia(valor))
    return NomesConferidos(nomes, tuple(avisos))
