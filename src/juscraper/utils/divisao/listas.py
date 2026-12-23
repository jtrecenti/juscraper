"""As listas do índice de uma janela (``BuscaComTeto.listas_da_janela``), no laço comum e na divisão.

O nome de cada lista nas mensagens da coleta parcial, a chave dela na pasta e
o que a pasta guarda das listas de uma janela para a retomada.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Generic, TypeVar

from juscraper.core.failures import descrever_erro
from juscraper.utils.pagination import descrever_paginas
from juscraper.utils.pagination.chaves import chaves_das_listas

from .busca import BuscaComTeto, ForaDasListas, ListaDoIndice, ListasDaJanela, SubdivisaoAnotada

if TYPE_CHECKING:
    from juscraper.utils.pagination import Retomada

_Pagina = TypeVar("_Pagina")


@dataclass(frozen=True)
class ListaEmCurso:
    """Uma lista entre várias do índice, para o texto do ``ColetaParcialError`` da falha nela.

    ``nome`` é o da :class:`ListaDoIndice`, ou a posição dela no índice, e ``seguintes``, o das listas que
    não foram pedidas. A lista única da busca ou da janela tem o texto do
    laço comum (``mensagem_de_coleta_parcial``).
    """

    tribunal: str
    nome: str
    seguintes: list[str]

    def mensagem(self, falhou: int, faltando: list[int] | None, n_baixadas: int, exc: Exception) -> str:
        """O texto da falha na página ``falhou`` de uma lista entre várias; ``faltando=None`` é a lista inteira.

        ``paginas=`` vale para todas as listas, e o texto não sugere pedir de
        novo só as que faltam. É o mesmo no laço comum e na divisão.
        """
        faltam = "a lista inteira" if faltando is None else f"as páginas {descrever_paginas(faltando)}"
        texto = (
            f"{self.tribunal}: a página {falhou} da lista {self.nome} falhou ({descrever_erro(exc)}), e a busca "
            f"parou. As {n_baixadas} página(s) baixadas antes estão, já lidas, no atributo .resultado do erro; "
            f"da lista {self.nome}, faltam {faltam}"
        )
        if not self.seguintes:
            return texto + "."
        return texto + f", e as listas seguintes, {', '.join(self.seguintes)}, não foram baixadas."


@dataclass(frozen=True)
class Lista(Generic[_Pagina]):
    """Uma lista do índice de uma janela: o pedido, a chave na pasta e o contexto da falha."""

    buscar: Callable[[int], _Pagina]
    chave: str
    contexto: ListaEmCurso


@dataclass(frozen=True)
class Anotacao:
    """O que a pasta guarda das listas de uma janela: o rótulo de cada uma, a descrição e o que ficou fora.

    Lida na retomada para repetir os avisos e, no dia subdividido, remontar as listas sem contar de novo.
    """

    rotulos: dict[str, str] = field(default_factory=dict)
    descricoes: dict[str, str] = field(default_factory=dict)
    fora: list[ForaDasListas] = field(default_factory=list)
    #: As listas na ordem do registro, para remontar a subdivisão.
    ordem: list[str] = field(default_factory=list)

    @property
    def subdivisao(self) -> SubdivisaoAnotada | None:
        """As descrições de todas as listas, na ordem; ``None`` se alguma não tem descrição."""
        if not self.ordem or any(chave not in self.descricoes for chave in self.ordem):
            return None
        return SubdivisaoAnotada([self.descricoes[chave] for chave in self.ordem], list(self.fora))

    @classmethod
    def ler(cls, retomada: Retomada | None, chave: str) -> Anotacao:
        """A anotação gravada na pasta para a janela ``chave``; vazia sem pasta ou sem anotação."""
        if retomada is None or not isinstance(valor := retomada.anotacao(chave), dict):
            return cls()
        return cls(
            dict(valor.get("rotulos", {})),
            dict(valor.get("descricoes", {})),
            [ForaDasListas(nome, n) for nome, n in valor.get("fora", [])],
            [filha for filha in retomada.filhas(chave) or [] if filha is not None],
        )

    @staticmethod
    def gravar(retomada: Retomada, chave: str, indice: list[Lista[_Pagina]], listas: ListasDaJanela[_Pagina]) -> None:
        """Anota na pasta o rótulo e a descrição de cada lista do ``indice`` e o que ficou ``fora`` delas."""
        descricoes = {
            lista.chave: lista.buscar.descricao
            for lista in indice
            if isinstance(lista.buscar, ListaDoIndice) and lista.buscar.descricao is not None
        }
        retomada.anotar(
            {
                "rotulos": {lista.chave: lista.contexto.nome for lista in indice},
                "descricoes": descricoes,
                "fora": [(item.nome, item.n) for item in listas.fora],
            },
            janela=chave,
        )


def listas_do_indice(
    busca: BuscaComTeto[_Pagina], listas: Sequence[Callable[[int], _Pagina]], retomada: Retomada | None,
    janela: str | None = None,
) -> Iterator[Lista[_Pagina]]:
    """Registra o índice e associa cada pedido à sua chave na pasta e ao texto da coleta parcial."""
    chaves = chaves_das_listas([
        lista.nome if isinstance(lista, ListaDoIndice) else str(i + 1) for i, lista in enumerate(listas)
    ])
    if retomada is not None:
        _descartar_listas_antigas(retomada, chaves, janela)
        retomada.registrar_filhas(list(chaves), janela=janela)
    nomes = [
        repr(lista.nome) if isinstance(lista, ListaDoIndice) else f"{i + 1} de {len(listas)}"
        for i, lista in enumerate(listas)
    ]
    for i, lista in enumerate(listas):
        yield Lista(lista, chaves[i], ListaEmCurso(busca.tribunal, nomes[i], nomes[i + 1:]))


def _descartar_listas_antigas(retomada: Retomada, chaves: list[str], janela: str | None) -> None:
    """Descarta as páginas gravadas das listas que a sessão anterior registrou e que o índice não traz mais.

    O índice mudou entre as sessões: elas repetiriam as das listas de agora no resultado.
    """
    for antiga in retomada.filhas(janela) or []:
        if antiga is not None and antiga not in chaves:
            retomada.descartar(antiga if janela is None else f"{janela}/{antiga}", incluir_subpartes=True)
