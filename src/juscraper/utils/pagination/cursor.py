"""O que é comum às buscas por cursor (DataJud ``listar_processos``, PDPJ ``pesquisa``) com e sem ``retomada``.

Na busca por cursor, cada pedido leva o cursor que a resposta anterior
devolveu, e não um número de página: a coleta só continua de onde parou se
souber o cursor da última unidade lida. :class:`ColetaPorCursor` guarda cada
unidade, na memória sem ``retomada`` e na pasta com ela (unidade ``cursor``,
gravada com o cursor da seguinte), e diz de onde a coleta começa; o laço de
cada portal fica no raspador, que o chama sem perguntar se há pasta.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Generic, TypeVar

from ...common.avisos import avisar
from .retomada import ExtrasDaUnidade

if TYPE_CHECKING:
    import pandas as pd

    from .retomada import Retomada

T = TypeVar("T")


class ColetaPorCursor(Generic[T]):
    """As unidades de uma busca por cursor, na memória (sem ``retomada``) ou na pasta.

    ``tabela`` converte o conteúdo de uma unidade na tabela que vai para a
    pasta; recebe ``None`` na unidade não pedida (``paginas``), que vai para a
    pasta sem linhas, só pelo cursor.

    Attributes:
        concluida: A parte chegou ao fim numa sessão anterior: nada a pedir.
        unidade: Número da próxima unidade, a partir de 1.
        cursor: O cursor de onde a próxima unidade parte (``None`` no começo).
        guardadas: O conteúdo das unidades pedidas, na ordem, sem ``retomada``;
            com ela, as linhas ficam na pasta e a lista fica vazia.
    """

    def __init__(
        self, retomada: Retomada | None, tabela: Callable[[T | None], pd.DataFrame], *, ate: int | None = None,
    ) -> None:
        """Começa do início sem ``retomada``; com ela, de onde a parte parou (:meth:`Retomada.retomar_cursor`).

        ``ate`` é a última unidade que interessa (a maior página de ``paginas``), ``None`` sem limite.
        """
        self._retomada = retomada
        self._ate = ate
        self._tabela = tabela
        inicio = (1, None) if retomada is None else retomada.retomar_cursor()
        self.concluida = inicio is None
        self.unidade, self.cursor = inicio or (1, None)
        self._primeira = self.unidade
        self.guardadas: list[T] = []

    @property
    def por_pedir(self) -> bool:
        """Há unidade a pedir: a parte não está concluída e a próxima não passa de ``ate``."""
        return not self.concluida and (self._ate is None or self.unidade <= self._ate)

    @property
    def na_pasta(self) -> bool:
        """A coleta grava na pasta: a unidade que não for guardada é pedida de novo na retomada."""
        return self._retomada is not None

    def observar(self, n_paginas: int, n_resultados: int | None) -> None:
        """Grava o total da primeira unidade da sessão e avisa se mudou desde as unidades gravadas.

        A busca por cursor não recomeça (``SO_AVISA`` em ``tests/test_retomada_gates.py``, com o motivo):
        as unidades gravadas ficam, com o aviso.
        """
        retomada = self._retomada
        if retomada is None or n_resultados is None or self.unidade != self._primeira:
            return
        if self._primeira > 1 and (texto := retomada.mudanca_de_total(n_paginas, n_resultados)):
            avisar(
                f"{texto} O que já está gravado em {retomada.pasta} foi mantido e pode repetir ou omitir itens em "
                "relação ao que vem agora; para a busca de agora inteira, use outra pasta."
            )
        retomada.registrar_totais(n_paginas, n_resultados)

    def guardar(self, conteudo: T | None, cursor: object) -> None:
        """Guarda a unidade lida com o ``cursor`` da seguinte; ``conteudo`` ``None`` é a não pedida."""
        if self._retomada is not None:
            self._retomada.gravar(self.unidade, self._tabela(conteudo), None, extras=ExtrasDaUnidade(cursor=cursor))
        elif conteudo is not None:
            self.guardadas.append(conteudo)
        self.unidade += 1
        self.cursor = cursor

    def concluir(self) -> None:
        """O cursor chegou ao fim: a parte concluída não é pedida de novo."""
        if self._retomada is not None:
            self._retomada.concluir()
