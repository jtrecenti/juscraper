"""Tipos reutilizados pelos schemas pydantic (refs #232).

Centraliza as coerções que aparecem em vários endpoints. Cada tipo usa
``Annotated[..., _ValidadorComum(...)]`` para colar a coerção no campo, em vez
de duplicar helpers ``coerce_*`` em quem chama (padrão novo no projeto, alinhado
ao pydantic v2).

Tipos disponíveis:

- :data:`InteiroSemBool` — inteiro que rejeita ``bool`` (inclusive
  ``numpy.bool_``) antes da coerção do pydantic, mantendo a coerção de textos
  numéricos. Use direto quando o endpoint tem domínio próprio que o piso de
  :data:`InteiroPositivo` atropelaria na mensagem (Falcão: 5 ou 10).
- :data:`InteiroPositivo` — :data:`InteiroSemBool` maior que zero.
- :data:`TamanhoPagina` — :data:`InteiroPositivo`, com o nome do campo de tamanho
  de página. Limites próprios do endpoint entram como ``Field(...)`` no campo.
- :data:`NoneUsaOPadrao` — ``NoneUsaOPadrao[T]``: o campo aceita ``None`` e o
  troca pelo padrão do campo.
- :data:`IdFiltro` — IDs internos do tribunal que aceitam ``int``, ``str`` ou
  ``list[int | str]``. Coage para ``str | None``, montando CSV quando lista;
  recusa id vazio (:func:`_coerce_id_filtro`). Use em campos cujo backend
  interpreta CSV (``classeTreeSelection.values``, ``assuntosTreeSelection.values``,
  ``secoesTreeSelection.values``, ``varasTreeSelection.values``, o
  ``idOrgaoJulgador`` do PDPJ) ou que o raspador separa em itens (seleção
  múltipla do eSAJ).
- :data:`SemItemVazio` — marca de ``Annotated`` para o filtro que aceita lista
  e não é id (nomes, siglas, códigos de domínio próprio): recusa item vazio na
  lista e faz do texto solto em branco "sem filtro" (:func:`_sem_item_vazio`).
- :data:`NomeOuLista` — filtro de nomes (ou de valores de um catálogo) que aceita
  vários: um nome ou uma lista, guardado como ``list[str] | None``, com a regra
  de :data:`SemItemVazio`. O download leva os nomes ao valor do portal por
  :class:`~juscraper.common.opcoes.Opcoes`.
- :data:`BuscarEm` — onde procurar ``pesquisa``: ``"ementa"`` ou
  ``"inteiro_teor"`` (ver ``docs/api-conventions.md``). Tribunal com valor
  próprio declara o seu ``Literal`` (STM: ``"numero"``).
- :data:`PaginasNormalizadas` — ``paginas`` depois da normalização, opaca
  (:class:`~juscraper.utils.pagination.Paginas`); tipo de
  :attr:`PaginasMixin.paginas_normalizadas`.
- :data:`DataConvertida` — data que o raspador converte de ``date``/``datetime``
  para o texto do backend antes do pydantic.

Campo que aceita mais do que a anotação declara o tipo de entrada em
``json_schema_input_type`` (no ``BeforeValidator`` do campo ou no
``field_validator(mode="before")``): é dali que ``docs/_filtros.py`` tira o tipo
da página de filtros e o teste de paridade, o das docstrings.
"""
from __future__ import annotations

from datetime import date
from numbers import Integral
from typing import TYPE_CHECKING, Annotated, Any, Literal, TypeAlias, TypeVar

from pydantic import (
    BeforeValidator,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    ValidationInfo,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import PydanticKnownError, PydanticUseDefault, core_schema

from juscraper.common.sob_demanda import pd, tipos_carregados

from ..common.celula import celula_vazia
from ..common.datas import _FORMATOS_ACEITOS
from ..common.selecao import Paginas


def _coerce_id_filtro(value: object) -> str | None:
    """Coage ``int | str | list[int | str] | None`` para ``str | None`` (CSV).

    ``None``, lista vazia e texto em branco (``""``, ``" "``) viram ``None``,
    "sem filtro", como em :func:`_sem_item_vazio`. Lista nao vazia vira CSV,
    sem os espacos em volta de cada id. Levanta ``ValueError`` (que o pydantic
    embrulha em ``ValidationError``) para tipo nao suportado e para id vazio ou
    so de espacos na lista ou entre virgulas (``"94,,1"``): o raspador separa
    o CSV em itens, e o vazio mandaria a busca com menos filtros do que o
    pedido, ou sem filtro nenhum.
    """
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        if not value:
            return None
        csv = ",".join(_id_como_texto(v) for v in value)
    elif isinstance(value, str) and not value.strip():
        return None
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
            f"o id aceita int ou str — recebeu {type(value).__name__} ({value!r})"
        )
    return str(int(value))


def _sem_item_vazio(valor: object, handler: ValidatorFunctionWrapHandler, info: ValidationInfo) -> object:
    """Texto solto em branco e lista vazia viram ``None``; item vazio na lista é recusado.

    ``""`` e ``" "`` soltos e ``[]`` são "sem filtro", como em
    :data:`IdFiltro`. O item vazio da lista (texto em branco, ``None``,
    ``NaN``, ``pd.NA``: :func:`~juscraper.common.celula.celula_vazia`) levanta
    ``ValueError``, que o pydantic embrulha em ``ValidationError``: o download
    o descartaria, e ``["", ""]`` buscaria sem o filtro. A conferência roda
    antes da validação do campo, para o ``None`` da lista sair com esta
    mensagem e não com a de tipo, e de novo na lista validada, que o pydantic
    também monta de ``set``, ``frozenset`` e gerador.
    """
    if isinstance(valor, str) and not valor.strip():
        return handler(None)
    if isinstance(valor, (list, tuple)):
        _recusar_item_vazio(valor, info)
    resultado = handler(valor)
    if isinstance(resultado, list):
        if not resultado:
            return handler(None)
        _recusar_item_vazio(resultado, info)
    return resultado


def _recusar_item_vazio(itens: list[object] | tuple[object, ...], info: ValidationInfo) -> None:
    vazios = [posicao for posicao, item in enumerate(itens, start=1) if celula_vazia(item)]
    if vazios:
        raise ValueError(
            f"{info.field_name} não aceita item vazio ou só de espaços na lista "
            f"(item {', '.join(map(str, vazios))} de {list(itens)!r}); para buscar sem o filtro, passe None."
        )


def _reject_bool(value: object) -> object:
    """Rejeita ``bool`` sem impedir a coercao de strings numericas para int.

    ``numpy.bool_`` nao herda de ``bool``, mas o pydantic o coage para ``int``
    do mesmo jeito; por isso entra na checagem.
    """
    if isinstance(value, (bool, *tipos_carregados("numpy", "bool_"))):
        # O pydantic só converte ValueError em ValidationError.
        raise ValueError("esperado um inteiro, não bool.")  # noqa: TRY004 - ver acima
    return value


class _ValidadorComum(BeforeValidator):
    """O ``BeforeValidator`` dos tipos deste módulo, com classe própria.

    Um ``BeforeValidator`` comum sumiria ao lado de outro no mesmo campo, do pydantic
    2.9 ao 2.11 (``tests/schemas/test_tipos_embrulhados.py`` reprova no piso do pydantic).
    """


# O tipo base e o de saida (o validador sempre devolve ``str | None``), para
# quem le o campo validado nao precisar de ``cast``. ``json_schema_input_type``
# mantem no JSON schema de entrada as formas aceitas.
IdFiltro = Annotated[
    str | None,
    _ValidadorComum(_coerce_id_filtro, json_schema_input_type=int | str | list[int | str] | None),
]
SemItemVazio = WrapValidator(_sem_item_vazio)
"""Marca de ``Annotated`` do filtro de lista que não é id: ``Annotated[list[str] | None, SemItemVazio]``.

Vai por último no ``Annotated``, para envolver os outros validadores do campo:
vê o valor cru antes deles e a lista validada depois.
"""


def _nome_vira_lista(valor: object) -> object:
    """Um nome solto vira lista; o nome em branco e o item vazio, :data:`SemItemVazio` já tratou."""
    return [valor] if isinstance(valor, str) else valor


NomeOuLista = Annotated[
    list[str] | None,
    _ValidadorComum(_nome_vira_lista, json_schema_input_type=str | list[str] | None),
    SemItemVazio,
]
"""Um nome ou uma lista de nomes: ``relator="Fulano"`` e ``relator=["Fulano", "Beltrano"]``.

Guardado como lista; o nome em branco é filtro ausente, e o item vazio na
lista é recusado (:data:`SemItemVazio`).
"""


NomesObrigatorios = Annotated[
    list[str],
    _ValidadorComum(_nome_vira_lista, json_schema_input_type=str | list[str]),
    SemItemVazio,
]
"""Como :data:`NomeOuLista`, no filtro sem o qual não há busca (o ``orgao_julgador`` do STJ)."""


_RECUSA_BOOL = _ValidadorComum(_reject_bool)
InteiroSemBool = Annotated[int, _RECUSA_BOOL]
# O piso vem antes da recusa de ``bool``, colado no ``int``: depois dela, o JSON schema sairia
# com ``"gt"``, que não é chave de JSON schema. É ``gt=0``, e não ``ge=1``, para não
# sobrescrever o ``ge`` do campo (``ge=5`` do ComunicaCNJ), que vai para o mesmo ``int``.
InteiroPositivo = Annotated[int, Field(gt=0), _RECUSA_BOOL]
TamanhoPagina = InteiroPositivo


def _none_usa_o_padrao(valor: object) -> object:
    if valor is None:
        raise PydanticUseDefault
    return valor


class _MarcaNoneUsaOPadrao:
    """Marca de :data:`NoneUsaOPadrao`, com classe própria pelo mesmo motivo de :class:`_ValidadorComum`."""

    def __get_pydantic_core_schema__(self, origem: object, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.no_info_before_validator_function(_none_usa_o_padrao, handler(origem))

    def __get_pydantic_json_schema__(
        self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        tipo = handler(schema)
        return {"anyOf": [tipo, {"type": "null"}]} if handler.mode == "validation" else tipo


_T = TypeVar("_T")
NoneUsaOPadrao = Annotated[_T, _MarcaNoneUsaOPadrao()]
"""``NoneUsaOPadrao[T]``: ``T`` ou ``None``, que vira o padrão do campo; o campo precisa de ``default``.
"""

BuscarEm = Literal["ementa", "inteiro_teor"]

PaginasNormalizadas = Paginas | None
"""``paginas`` depois da validacao: ``None`` (todas) ou :class:`~juscraper.utils.pagination.Paginas`, opaca."""


def _ja_convertida(valor: object) -> object:
    return valor


*_ANTERIORES, _ULTIMO = (f"``{formato}``" for formato in _FORMATOS_ACEITOS)
REGRA_DA_DATA = f"Dia inclusive. Aceita {', '.join(_ANTERIORES)} ou {_ULTIMO}."
"""A descrição de todo filtro de data; o filtro com descrição própria a repete no fim."""

DataConvertida = Annotated[
    str | None,
    _ValidadorComum(_ja_convertida, json_schema_input_type=str | date | None),
    Field(description=REGRA_DA_DATA),
]
"""Data já no texto do backend, que o método público aceita também como ``date``/``datetime``.

O validador não converte nada: a conversão é do raspador, que conhece o formato
do backend (``coerce_brazilian_date`` no pipeline de entrada, ou um
``model_validator`` do schema). Ele só declara o tipo de entrada.
"""


class _ConfereTabela:
    """Validador do ``DataFrame``, com a recusa do ``isinstance`` do pydantic, sem o pandas na montagem do schema."""

    @property
    def json_schema_input_type(self) -> type[pd.DataFrame]:
        """O tipo de entrada do campo, lido pela página de filtros e pelo teste das assinaturas."""
        return pd.DataFrame

    @staticmethod
    def _validar(valor: object) -> object:
        if not isinstance(valor, pd.DataFrame):
            raise PydanticKnownError("is_instance_of", {"class": "DataFrame"})
        return valor

    def __get_pydantic_core_schema__(
        self, _source_type: object, _handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_plain_validator_function(self._validar)


# Campo que recebe um ``DataFrame``; com ``pd.DataFrame`` na anotação, o pydantic carregaria o pandas com o schema.
if TYPE_CHECKING:
    TabelaDeEntrada: TypeAlias = pd.DataFrame
else:
    TabelaDeEntrada = Annotated[Any, _ConfereTabela()]
