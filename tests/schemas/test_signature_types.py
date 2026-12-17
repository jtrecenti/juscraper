"""Parametro explicito do metodo publico tem a anotacao do campo do schema.

Para cada par (schema ``Input*`` mapeado em
:mod:`tests.schemas._registro`, metodo publico ``<endpoint>`` ou
``<endpoint>_download``), todo campo do schema que e parametro explicito do
metodo precisa ter na assinatura a anotacao do schema
(``model_fields[campo].annotation``). Sem isso, o editor e o mypy do usuario
aceitam o que o pydantic recusa (``tipo_decisao="acordao"``) ou recusam o que
funciona.

A assinatura so difere do schema quando o pipeline aceita mais do que o schema
declara, porque converte o valor antes do pydantic. Essas diferencas sao regras
por categoria (:data:`REGRAS`). Os filtros em ``**kwargs`` são conferidos em
``test_docstring_parity``.
"""
from __future__ import annotations

import inspect
import typing
from collections.abc import Callable
from datetime import date

import numpy as np
import pytest
from pydantic.fields import FieldInfo

from juscraper.schemas import PaginasMixin
from juscraper.schemas.lote import IdsDoLote
from juscraper.utils.params import DATE_CANONICAL
from tests.schemas._registro import is_stub, schemas_mapeados


class Caso(typing.NamedTuple):
    sigla: str
    metodo_nome: str
    campo: str
    metodo: Callable[..., object]
    info: FieldInfo
    parametro: inspect.Parameter


#: Anotacao canonica de ``paginas`` nas assinaturas. ``normalize_paginas`` roda
#: antes do pydantic, aceita inteiro do numpy e qualquer ``list``; o pydantic
#: coage os itens (``np.int64(2)``, ``"3"``). ``list[int]`` recusaria
#: ``list[np.int64]`` no mypy.
PAGINAS_ASSINATURA = int | np.integer | list | range | None


def _regra_ids_do_lote(caso: Caso) -> object:
    """Campo com :class:`IdsDoLote` anota o id ou a coleção que aceita (:attr:`IdsDoLote.assinatura`).

    O schema guarda a coleção como lista e não confere os itens: o id inválido
    (a célula vazia) vira linha ``entrada_invalida``, sem recusar o lote.
    """
    marca = IdsDoLote.no_campo(caso.info)
    return None if marca is None else marca.assinatura


def _regra_data_canonica(caso: Caso) -> object:
    """Data canonica aceita ``date``, que o pipeline converte antes do pydantic.

    Ver :class:`juscraper.schemas.DataJulgamentoMixin` e ``test_date_annotations``.
    """
    if caso.campo in DATE_CANONICAL:
        return caso.info.annotation | date
    return None


def _regra_paginas(caso: Caso) -> object:
    """``paginas`` herdado de :class:`PaginasMixin` usa :data:`PAGINAS_ASSINATURA`."""
    if caso.campo == "paginas" and caso.info.annotation == PaginasMixin.model_fields["paginas"].annotation:
        return PAGINAS_ASSINATURA
    return None


def _regra_none_usa_o_padrao(caso: Caso) -> object:
    """``None`` como "usa o padrao do schema": o metodo nao repassa o ``None`` ao pydantic."""
    anotacao = caso.info.annotation
    if caso.parametro.default is None and not caso.info.is_required() and not _aceita_none(anotacao):
        assert anotacao is not None  # _aceita_none(None) é True
        return anotacao | None
    return None


def _regra_pesquisa_none(caso: Caso) -> object:
    """``pesquisa`` obrigatorio pode ter default ``None``: sem termo, o pipeline levanta ``TypeError``."""
    anotacao = caso.info.annotation
    if caso.campo == "pesquisa" and caso.info.is_required() and caso.parametro.default is None and anotacao is not None:
        return anotacao | None
    return None


#: Diferencas legitimas entre assinatura e schema, por categoria. A primeira
#: que se aplica ao campo da a anotacao esperada; sem nenhuma, vale a do schema.
REGRAS: dict[str, Callable[[Caso], object]] = {
    "ids_do_lote": _regra_ids_do_lote,
    "data_canonica": _regra_data_canonica,
    "paginas": _regra_paginas,
    "none_usa_o_padrao": _regra_none_usa_o_padrao,
    "pesquisa_none": _regra_pesquisa_none,
}


def _aceita_none(anotacao: object) -> bool:
    return anotacao is None or type(None) in typing.get_args(anotacao)


def _esperada(caso: Caso) -> tuple[str, object]:
    """Regra aplicável ou anotação do próprio schema."""
    for nome, regra in REGRAS.items():
        esperada = regra(caso)
        if esperada is not None:
            return nome, esperada
    return "schema", caso.info.annotation


def _casos() -> list[Caso]:
    """Campos do schema que sao parametro explicito do endpoint ou do ``_download``.

    O endpoint e obrigatorio (``test_schema_coverage`` garante que existe e nao
    e stub); so o ``<endpoint>_download`` pode faltar.
    """
    casos: list[Caso] = []
    for par in schemas_mapeados():
        schema = par.schema
        metodos = {par.endpoint: getattr(par.raspador, par.endpoint)}
        download = getattr(par.raspador, f"{par.endpoint}_download", None)
        if download is not None and not is_stub(download):
            metodos[f"{par.endpoint}_download"] = download
        for nome, metodo in metodos.items():
            parametros = inspect.signature(metodo).parameters
            casos.extend(
                Caso(par.sigla, nome, campo, metodo, info, parametros[campo])
                for campo, info in schema.model_fields.items()
                if campo in parametros
            )
    return casos


CASOS = _casos()


def test_ha_parametros_explicitos_com_campo_no_schema():
    # Cada raspador com schema tem pelo menos um parâmetro conferido.
    assert {c.sigla for c in CASOS} == {par.sigla for par in schemas_mapeados()}
    assert any(typing.get_origin(c.info.annotation) is typing.Literal for c in CASOS)


def test_regras_em_uso():
    """Regra que nenhum caso usa esta obsoleta: remova-a."""
    usadas = {_esperada(caso)[0] for caso in CASOS}
    assert not REGRAS.keys() - usadas


@pytest.mark.parametrize("caso", CASOS, ids=[f"{c.sigla}.{c.metodo_nome}.{c.campo}" for c in CASOS])
def test_assinatura_anota_o_tipo_do_schema(caso: Caso):
    anotacao = typing.get_type_hints(caso.metodo)[caso.campo]
    anotacao_schema = caso.info.annotation
    local = f"{caso.sigla}.{caso.metodo_nome}({caso.campo})"
    origem, esperada = _esperada(caso)
    assert anotacao == esperada, (
        f"{local} esta anotado como {anotacao}, mas o esperado ({origem}) e {esperada}; "
        f"o schema declara {anotacao_schema}. Use na assinatura o tipo do schema, ou "
        "registre a diferenca numa regra deste arquivo, com o motivo."
    )
