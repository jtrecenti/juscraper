"""Campos de seleção múltipla do eSAJ: comarca, relator e juiz prolator no ``cjsg``, magistrado no ``cjpg``.

No formulário, cada um é um ``spwInputSelect`` com ``multiplaSelecao="true"``:
uma caixa de digitação (os campos de código e o de nome) e a lista dos itens
escolhidos. Cada item escolhido vai no corpo como ``<property>[<i>].<campo>``,
o nome que ``getColumnId`` do ``spwConcatenado.js`` monta; só esse campo
indexado filtra (#1098, a comarca), e uma lista de itens dá a soma deles (OU).

Os contadores ``contador<tag>`` e ``contadorMaior<tag>`` levam a quantidade de
itens escolhidos, como o navegador: ``0`` sem item, ``1`` com um, ``2`` com
dois (conferido no ``cjsg/consultaCompleta.do`` do TJSP em 18/12/2026, com a
comarca; no TJAC, no TJAM, no TJCE e no TJMS, o total sem comarca é o
mesmo com ``0`` e com ``1``). As caixas de digitação vão vazias: o navegador
as preenche com o último item escolhido, mas o servidor as ignora.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SelecaoMultipla:
    """Um campo de seleção múltipla do formulário do eSAJ.

    Attributes:
        tag: ``id`` do ``spwInputSelect`` no formulário (``comarca``, ``agente``).
        propriedade: ``property`` do ``spwInputSelect`` (``dados.comarcas``),
            prefixo do campo indexado.
        codigos: Campos de código do item, na ordem do formulário. Cada item
            leva o id em todos eles.
        nome: Campo do nome do item.
    """

    tag: str
    propriedade: str
    codigos: tuple[str, ...]
    nome: str

    def campos_indexados(self, ids: str | None) -> dict[str, str]:
        """Campos do corpo para os ids escolhidos (CSV de :data:`IdFiltro`), um item por id.

        Sem id, nenhum campo vai, como no navegador.
        """
        return {
            f"{self.propriedade}[{i}].{campo}": id_
            for i, id_ in enumerate(_itens(ids))
            for campo in self.codigos
        }

    def campos_do_formulario(self, ids: str | None) -> dict[str, str]:
        """O bloco do ``spwInputSelect`` no corpo da busca, na ordem do navegador.

        A lista dos escolhidos, os contadores com a quantidade de itens, as
        caixas de digitação vazias e, por fim, os campos indexados.
        """
        contador = str(len(_itens(ids)))
        caixas = dict.fromkeys(self.campos, "")
        return {
            f"{self.tag}SelectedEntitiesList": "",
            f"contador{self.tag}": contador,
            f"contadorMaior{self.tag}": contador,
            **caixas,
            **self.campos_indexados(ids),
        }

    @property
    def campos(self) -> tuple[str, ...]:
        """Os campos de código e o de nome, na ordem da caixa de digitação."""
        return (*self.codigos, self.nome)


def _itens(ids: str | None) -> list[str]:
    """Os ids do CSV de :data:`IdFiltro`, sem espaços e sem itens vazios (``"14563, 10145"``)."""
    return [id_.strip() for id_ in (ids or "").split(",") if id_.strip()]


COMARCAS_CJSG = SelecaoMultipla("comarca", "dados.comarcas", ("cdComarca",), "nmComarca")
