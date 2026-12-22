"""Gera a página de filtros (``filtros.qmd``) a partir dos schemas pydantic.

Cada schema ``Input*`` de um método público com ``**kwargs`` ganha uma seção,
com âncora no nome do schema (``filtros.qmd#InputCJSGTJSP``), que lista os
campos fora da assinatura do método: nome, tipo aceito, padrão, limite
(:func:`limite`) e a ``Field(description=...)``. A docstring do método
remete a essa seção (``docs/_dev/docstrings.md`` > **Filtros e aliases**).

Os pares (raspador, método, schema) vêm do registro que os testes já mantêm,
``tests/schemas/_registro.py``: a âncora é do schema, e não do raspador, porque
o método herdado (o ``cjsg`` dos cinco eSAJ-puros) tem uma docstring só.

O tipo aceito sai do próprio schema (:func:`tipo_de_entrada`); os testes de
paridade e do HTML importam este módulo, para que a página e os testes leiam a
mesma fonte.
"""

from __future__ import annotations

import json
import re
import sys
import types
import typing
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from pydantic_core import PydanticUndefined

from juscraper.schemas import NoneUsaOPadrao

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:  # o Quarto roda a página com docs/ como pasta de trabalho
    sys.path.insert(0, str(RAIZ))

from tests._tooling import carregar_script  # noqa: E402 - depende do sys.path acima
from tests.schemas._registro import aceita_kwargs, parametros_explicitos, schemas_mapeados  # noqa: E402

#: Trecho que marca, na docstring, a remissão à página: ``(../filtros.qmd#<Schema>)``.
REMISSAO = "../filtros.qmd#"
#: A marca que :data:`~juscraper.schemas.NoneUsaOPadrao` põe no ``Annotated``.
_NONE_USA_O_PADRAO = typing.get_args(NoneUsaOPadrao)[1]
_ANCORA = re.compile(re.escape(REMISSAO) + r"(\w+)")


def ancoras_citadas(doc: str) -> list[str]:
    """Nomes de schema que a docstring ``doc`` cita na remissão à página."""
    return _ANCORA.findall(doc)


@cache
def _exibicao() -> dict[str, tuple[bool, int, str]]:
    """Sigla -> (é agregador, posição, nome exibido), na ordem e com os nomes da tabela de cobertura."""
    tabela = carregar_script("tabela_cobertura", RAIZ / "scripts" / "tabela_cobertura.py")
    grupos = tabela.em_exibicao(tabela.cobertura())
    return {
        raspador["sigla"]: (grupo == "agregadores", posicao, raspador["nome"])
        for grupo in ("tribunais", "agregadores")
        for posicao, raspador in enumerate(grupos[grupo])
    }


@dataclass(frozen=True)
class Secao:
    """Seção da página: um schema e os métodos que o usam por ``**kwargs``."""

    schema: type[BaseModel]
    metodos: tuple[tuple[type, str], ...]
    siglas: tuple[str, ...]

    @property
    def ancora(self) -> str:
        return self.schema.__name__

    @property
    def agregador(self) -> bool:
        return _exibicao()[self.siglas[0]][0]

    def campos(self) -> list[str]:
        """Campos do schema fora da assinatura de todos os métodos da seção."""
        explicitos = set.intersection(*(parametros_explicitos(getattr(dono, nome)) for dono, nome in self.metodos))
        return [nome for nome in self.schema.model_fields if nome not in explicitos]


@cache
def secoes() -> tuple[Secao, ...]:
    """Uma :class:`Secao` por schema de método com ``**kwargs``, tribunais antes de agregadores."""
    metodos: dict[type[BaseModel], dict[tuple[type, str], None]] = {}
    siglas: dict[type[BaseModel], set[str]] = {}
    for par in schemas_mapeados():
        dono = next(classe for classe in par.raspador.__mro__ if par.endpoint in vars(classe))
        if not aceita_kwargs(getattr(dono, par.endpoint)):
            continue
        metodos.setdefault(par.schema, {})[dono, par.endpoint] = None
        siglas.setdefault(par.schema, set()).add(par.sigla)
    exibicao = _exibicao()
    todas = [
        Secao(schema, tuple(metodos[schema]), tuple(sorted(siglas[schema], key=exibicao.__getitem__)))
        for schema in metodos
    ]
    return tuple(sorted(todas, key=lambda s: ([exibicao[sigla] for sigla in s.siglas], [n for _, n in s.metodos])))


@cache
def _por_ancora() -> dict[str, Secao]:
    return {secao.ancora: secao for secao in secoes()}


def secao_do_schema(nome: str) -> Secao | None:
    return _por_ancora().get(nome)


def _declarado(entrada: object) -> bool:
    return entrada is not PydanticUndefined and entrada is not Any


def tipo_de_entrada(schema: type[BaseModel], nome: str) -> object:
    """Tipo que o filtro aceita: o ``json_schema_input_type`` declarado no schema, ou a anotação.

    Campo que aceita mais do que a anotação declara o tipo de entrada no
    validador: no ``field_validator(mode="before")`` (TJRS ``secao``) ou no
    ``BeforeValidator`` do ``Annotated`` (``IdFiltro``, ``DataConvertida``).
    O campo :data:`~juscraper.schemas.NoneUsaOPadrao` aceita a anotação ou ``None``.
    """
    tipo: Any = _tipo_declarado(schema, nome)
    return tipo | None if _NONE_USA_O_PADRAO in schema.model_fields[nome].metadata else tipo


def _tipo_declarado(schema: type[BaseModel], nome: str) -> object:
    for decorador in schema.__pydantic_decorators__.field_validators.values():
        if nome in decorador.info.fields and _declarado(decorador.info.json_schema_input_type):
            return decorador.info.json_schema_input_type
    campo = schema.model_fields[nome]
    for metadado in campo.metadata:
        entrada = getattr(metadado, "json_schema_input_type", PydanticUndefined)
        if _declarado(entrada):
            return entrada
    return campo.annotation


def formatar_tipo(tipo: object) -> str:
    """Tipo como a página e a docstring o escrevem: ``Literal["a", "b"] | None``, com ``None`` no fim."""
    origem = typing.get_origin(tipo)
    argumentos = typing.get_args(tipo)
    if origem is typing.Annotated:
        return formatar_tipo(argumentos[0])
    if origem in (typing.Union, types.UnionType):
        nulo = type(None) in argumentos
        partes = [formatar_tipo(arg) for arg in argumentos if arg is not type(None)]
        return " | ".join(partes + ["None"] * nulo)
    if origem is Literal:
        return "Literal[" + ", ".join(json.dumps(valor, ensure_ascii=False) for valor in argumentos) + "]"
    if tipo is None or tipo is type(None):
        return "None"
    if origem is not None:
        return f"{origem.__name__}[{', '.join(map(formatar_tipo, argumentos))}]"
    return getattr(tipo, "__name__", str(tipo))


def _rotulo(secao: Secao) -> str:
    siglas = [_exibicao()[sigla][2] for sigla in secao.siglas]
    quem = ", ".join(siglas[:-1]) + " e " + siglas[-1] if len(siglas) > 1 else siglas[0]
    return f"{quem}: " + ", ".join(dict.fromkeys(f"`{nome}`" for _, nome in secao.metodos))


def _numero(valor: float) -> str:
    return f"{valor:,}".replace(",", ".")


def limite(schema: type[BaseModel], nome: str) -> str | None:
    """O limite das restrições ``ge``, ``gt`` e ``le`` do campo, como a página o escreve: ``de 1 a 250``, ``mínimo 1``.

    A descrição do campo não repete o número (``docs/_dev/docstrings.md`` > **Estado-alvo e definição de pronto**).
    """
    metadados = schema.model_fields[nome].metadata
    # O tipo (``InteiroPositivo``, ``gt=0``) e o campo (``ge=5``) somam restrições: vale a mais estreita.
    # Os campos com ``gt`` são inteiros, e ``gt=0`` é o mínimo 1.
    pisos = [m.ge for m in metadados if getattr(m, "ge", None) is not None]
    pisos += [m.gt + 1 for m in metadados if getattr(m, "gt", None) is not None]
    minimo = max(pisos, default=None)
    maximo = min((m.le for m in metadados if getattr(m, "le", None) is not None), default=None)
    if minimo is not None and maximo is not None:
        return f"de {_numero(minimo)} a {_numero(maximo)}"
    if minimo is not None:
        return f"mínimo {_numero(minimo)}"
    return None if maximo is None else f"máximo {_numero(maximo)}"


def _resto(schema: type[BaseModel], nome: str) -> str:
    """O que a linha do campo diz depois do nome: tipo, padrão, limite e descrição."""
    info = schema.model_fields[nome]
    padrao = "obrigatório" if info.is_required() else f"padrão `{info.get_default(call_default_factory=True)!r}`"
    partes = [f"`{formatar_tipo(tipo_de_entrada(schema, nome))}`", padrao, limite(schema, nome)]
    return f"({', '.join(filter(None, partes))}). {info.description or ''}".rstrip()


def _linhas(secao: Secao) -> list[str]:
    """Uma linha por campo; o ``*_fim`` logo depois do ``*_inicio``, com o mesmo tipo e descrição, divide a linha."""
    campos = secao.campos()
    restos = {nome: _resto(secao.schema, nome) for nome in campos}
    juntos = {
        fim
        for inicio, fim in pairwise(campos)
        if fim == inicio.removesuffix("_inicio") + "_fim" != inicio + "_fim" and restos[inicio] == restos[fim]
    }
    return [
        f"* `{nome}`" + (f", `{seguinte}`" if seguinte in juntos else "") + f" {restos[nome]}"
        for nome, seguinte in zip(campos, [*campos[1:], None], strict=False)  # o último não tem seguinte
        if nome not in juntos
    ]


def markdown() -> str:
    """O Markdown da página: uma seção por schema, agrupadas em tribunais e agregadores."""
    partes = []
    for agregador, titulo in ((False, "Tribunais"), (True, "Agregadores")):
        partes.append(f"## {titulo}")
        for secao in secoes():
            if secao.agregador is agregador:
                partes += [
                    f"### {_rotulo(secao)} {{#{secao.ancora}}}",
                    f"Filtros de `{secao.ancora}`, passados por `**kwargs`.",
                    "\n".join(_linhas(secao)) or "Sem filtros fora da assinatura.",
                ]
    return "\n\n".join(partes) + "\n"
