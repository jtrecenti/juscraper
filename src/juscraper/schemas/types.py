"""Type aliases reutilizados pelos schemas pydantic (refs #232).

Centraliza coercoes que aparecem em multiplos endpoints. Cada alias usa
``Annotated[..., BeforeValidator(...)]`` para colar a coercao no field, em vez
de duplicar helpers ``coerce_*`` no caller (padrao novo no projeto, alinhado a
pydantic v2).

Tipos disponiveis:

- :data:`InteiroSemBool` — inteiro que rejeita ``bool`` (inclusive
  ``numpy.bool_``) antes da coercao do pydantic, mantendo a coercao de strings
  numericas. Base de :data:`TamanhoPagina`; use direto quando o endpoint tem
  dominio proprio que o ``ge=1`` atropelaria na mensagem (Falcao: 5 ou 10).
- :data:`TamanhoPagina` — :data:`InteiroSemBool` positivo. Limites proprios do
  endpoint entram como ``Field(...)`` no campo.
- :data:`IdFiltro` — IDs internos do tribunal que aceitam ``int``, ``str`` ou
  ``list[int | str]``. Coage para ``str | None``, montando CSV quando lista;
  recusa id vazio (:func:`_coerce_id_filtro`). Use em campos cujo backend
  interpreta CSV (``classeTreeSelection.values``, ``assuntosTreeSelection.values``,
  ``secoesTreeSelection.values``, ``varasTreeSelection.values``) ou que o
  raspador separa em itens (seleção múltipla do eSAJ).
- :data:`BuscarEm` — onde procurar ``pesquisa``: ``"ementa"`` ou
  ``"inteiro_teor"`` (ver ``docs/api-conventions.qmd``). Tribunal com valor
  proprio declara o seu ``Literal`` (STM: ``"numero"``).
- :data:`PaginasNormalizadas` — ``paginas`` depois da normalizacao, opaca
  (:class:`~juscraper.utils.pagination.Paginas`); tipo de
  :attr:`PaginasMixin.paginas_normalizadas`.
"""
from __future__ import annotations

from numbers import Integral
from typing import Annotated, Literal

import numpy as np
from pydantic import BeforeValidator, Field

from ..core.celula import celula_vazia
from ..utils.pagination import Paginas


def _coerce_id_filtro(value: object) -> str | None:
    """Coage ``int | str | list[int | str] | None`` para ``str | None`` (CSV).

    ``None`` e lista vazia viram ``None``; ``""`` fica ``""``, como antes: os
    dois sao "sem filtro". Lista nao vazia vira CSV, sem os espacos em volta
    de cada id. Levanta ``ValueError`` (que o pydantic embrulha em
    ``ValidationError``) para tipo nao suportado e para id vazio ou so de
    espacos, solto ou na lista: o raspador separa o CSV em itens, e o vazio
    mandaria a busca com menos filtros do que o pedido, ou sem filtro nenhum.
    """
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        if not value:
            return None
        csv = ",".join(_id_como_texto(v) for v in value)
    elif isinstance(value, str) and not value:
        return ""
    else:
        csv = _id_como_texto(value)
    ids = [id_.strip() for id_ in csv.split(",")]
    if "" in ids:
        raise ValueError(
            f"IdFiltro não aceita id vazio ou só de espaços (recebeu {value!r}); "
            "para buscar sem o filtro, passe None."
        )
    return ",".join(ids)


def _id_como_texto(value: object) -> str:
    """Um id como texto: ``str`` ou inteiro (``numpy.int64`` de ``list(serie)`` incluso).

    O vazio de coluna (``None``, ``NaN``, ``pd.NA``) sai ``""``, que
    :func:`_coerce_id_filtro` recusa como id vazio. O ``bool`` do Python e
    ``Integral`` (``classe=True`` viraria ``"True"``) e sai recusado, como o
    ``numpy.bool_``, que nao e; o ``float`` tambem (``94.0`` vem da coluna de
    ids com valor faltando).
    """
    if isinstance(value, str):
        return value
    if celula_vazia(value):
        return ""
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise ValueError(  # noqa: TRY004 - o pydantic só converte ValueError em ValidationError
            f"IdFiltro aceita int, str, list ou None — recebeu {type(value).__name__} ({value!r})"
        )
    return str(int(value))


def _reject_bool(value: object) -> object:
    """Rejeita ``bool`` sem impedir a coercao de strings numericas para int.

    ``numpy.bool_`` nao herda de ``bool``, mas o pydantic o coage para ``int``
    do mesmo jeito; por isso entra na checagem.
    """
    if isinstance(value, (bool, np.bool_)):
        # O pydantic só converte ValueError em ValidationError.
        raise ValueError("esperado um inteiro, não bool.")  # noqa: TRY004 - ver acima
    return value


# O tipo base e o de saida (o validador sempre devolve ``str | None``), para
# quem le o campo validado nao precisar de ``cast``. ``json_schema_input_type``
# mantem no JSON schema de entrada as formas aceitas.
IdFiltro = Annotated[
    str | None,
    BeforeValidator(_coerce_id_filtro, json_schema_input_type=int | str | list[int | str] | None),
]
InteiroSemBool = Annotated[int, BeforeValidator(_reject_bool)]
TamanhoPagina = Annotated[InteiroSemBool, Field(ge=1)]

BuscarEm = Literal["ementa", "inteiro_teor"]

PaginasNormalizadas = Paginas | None
"""``paginas`` depois da validacao: ``None`` (todas) ou :class:`~juscraper.utils.pagination.Paginas`, opaca."""
