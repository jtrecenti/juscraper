"""A identidade da busca que a pasta da retomada guarda no manifesto (:mod:`.retomada`).

Tribunal, método e os parâmetros validados; o campo de lista de ids marcado
com :class:`ImpressaoNaIdentidade` entra pelo sha256 da lista.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from .selecao import identificar_selecao

if TYPE_CHECKING:
    from pydantic import BaseModel
    from pydantic.fields import FieldInfo


class ImpressaoNaIdentidade:
    """Marca do campo que entra na busca da pasta só pela impressão: ``Annotated[list[str], ImpressaoNaIdentidade()]``.

    É a do campo que recebe uma lista de ids (``id_cnj``, ``id_processo``),
    que vai a dezenas de milhares: :func:`identidade_da_busca` grava o sha256
    dela (:func:`impressao_dos_itens`), e não a lista. O campo de lista de um
    schema com ``retomada`` leva a marca, ``exclude`` ou entra na lista dos
    filtros de busca da guarda (``tests/schemas/test_retomada_identidade.py``).
    """

    @staticmethod
    def no_campo(campo: FieldInfo) -> bool:
        """``True`` se o campo do schema leva a marca."""
        return any(isinstance(marca, ImpressaoNaIdentidade) for marca in campo.metadata)


def impressao_dos_itens(itens: Iterable[object]) -> str:
    """O sha256 da lista de itens em JSON, em texto: a lista de itens na busca da pasta, sem guardá-la inteira.

    Outra lista (outro item, outra ordem) é outra busca, e a pasta a recusa.
    O item que o JSON não representa (uma data) entra pelo texto dele.
    """
    return hashlib.sha256(json.dumps(list(itens), ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _impressoes_marcadas(inp: BaseModel) -> dict[str, str | None]:
    """A impressão de cada campo de ``inp`` com :class:`ImpressaoNaIdentidade` (e sem ``exclude``).

    O texto só entra como a lista de um item.
    """
    impressoes: dict[str, str | None] = {}
    for nome, campo in type(inp).model_fields.items():
        if not campo.exclude and ImpressaoNaIdentidade.no_campo(campo):
            valor = getattr(inp, nome)
            itens = [valor] if isinstance(valor, str) else valor
            impressoes[nome] = None if valor is None else impressao_dos_itens(itens)
    return impressoes


def identidade_da_busca(
    inp: BaseModel, *, tribunal: str, metodo: str, extra: dict[str, Any] | None = None
) -> dict[str, Any]:
    """A busca que a pasta guarda: tribunal, método e os parâmetros validados, sem a própria ``retomada``.

    A seleção ``paginas`` entra na forma canônica (``paginas=3`` e
    ``range(1, 4)`` são a mesma), e a pasta só retoma a mesma seleção. O
    campo com :class:`ImpressaoNaIdentidade` entra pelo sha256 da lista
    (o id só, como a lista dele). ``extra`` acrescenta à busca o que não
    está no schema (as chaves dos itens de uma tabela de entrada, por
    exemplo), em JSON. O campo que guarda uma tabela (``DataFrame``) não
    entra: quem a recebe põe em ``extra`` as colunas que identificam os itens
    dela. O campo com o nome de uma chave de ``extra`` também não: o valor de
    ``extra`` toma o lugar dele.
    """
    extra = {**_impressoes_marcadas(inp), **(extra or {})}
    tabelas = {nome for nome, valor in inp if hasattr(valor, "columns") and hasattr(valor, "itertuples")}
    busca = inp.model_dump(mode="json", exclude={"retomada", "paginas", *tabelas, *extra})
    busca["paginas"] = identificar_selecao(getattr(inp, "paginas_normalizadas", None))
    busca.update(extra)
    return {"tribunal": tribunal, "metodo": metodo, "busca": busca}
