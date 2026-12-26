"""Os filtros pelo nome conferidos nas listas de opções que o portal publica, antes da busca."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import chain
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


def _conferir_filtro(digitados: list[str], opcoes: Opcoes[str], *, varios: bool) -> tuple[list[str], list[str]]:
    """O que os nomes de um filtro mandam ao portal e, na lista incompleta, os que não estão nela."""
    if opcoes.completa and not varios:
        return [opcoes.valor(nome) for nome in digitados], []
    da_lista = {nome: opcoes.grafias(nome) if varios else [] for nome in digitados}
    fora = [nome for nome, grafias in da_lista.items() if not grafias]
    if opcoes.completa:
        opcoes.valores(fora)  # Levanta com todos os que faltam numa mensagem só.
        return list(dict.fromkeys(chain(*da_lista.values()))), []
    return list(dict.fromkeys(chain(*((nome, *grafias) for nome, grafias in da_lista.items())))), fora


def _avisos_dos_de_fora(fora: list[str], opcoes: Opcoes[str], *, entre_varios: bool) -> list[str]:
    """Os avisos guardados para a busca que der zero; o do nome pedido junto de outros sai já."""
    if not entre_varios:
        return [opcoes.aviso_de_busca_vazia(nome) for nome in fora]
    for nome in fora:
        avisar(opcoes.aviso_entre_varios(nome))
    return []


def conferir_nomes(
    valores: Mapping[str, str | Sequence[str] | None], opcoes_de: Callable[[str], Opcoes[str]], *, varios: bool
) -> NomesConferidos:
    """Leva cada filtro de ``valores`` ao nome da lista de ``opcoes_de(filtro)``, que só é lida se ele veio.

    Args:
        valores: O nome digitado em cada filtro, ou os nomes, com ``varios``; ``None`` ou em branco fica de fora.
        opcoes_de: A lista de opções do filtro.
        varios: O portal aceita vários nomes por filtro: as opções que só diferem por acento, caixa ou espaço vão
            juntas, salvo quando o nome é exatamente o de uma.

    O nome fora de uma lista incompleta, pedido junto de outros no mesmo filtro, avisa aqui: o total da busca não
    mostraria a falta dele.

    Raises:
        ValueError: O nome fora de uma lista completa, com os mais parecidos, ou, sem ``varios``, que casa com mais
            de uma opção e não é exatamente o nome de uma.
    """
    nomes: dict[str, list[str]] = {}
    avisos: list[str] = []
    for filtro, valor in valores.items():
        digitados = [nome for nome in ([valor] if isinstance(valor, str) else valor or ()) if nome.strip()]
        if digitados:
            nomes[filtro], fora = _conferir_filtro(digitados, opcoes := opcoes_de(filtro), varios=varios)
            avisos += _avisos_dos_de_fora(fora, opcoes, entre_varios=len(digitados) > 1)
    return NomesConferidos(nomes, tuple(avisos))
