"""A lista que a divisão por data abre e o que a pasta guarda das listas de uma janela."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Generic, TypeVar

from juscraper.utils.busca_com_teto import ForaDasListas, ListaDoIndice, ListaEmCurso, ListasDaJanela, SubdivisaoAnotada

if TYPE_CHECKING:
    from juscraper.utils.pagination.retomada import Retomada

_Pagina = TypeVar("_Pagina")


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
        valor = None if retomada is None else retomada.anotacao(chave)
        if retomada is None or not isinstance(valor, dict):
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
