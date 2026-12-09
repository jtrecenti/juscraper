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
por categoria (:data:`REGRAS`); campo a campo, so :data:`AMPLIADOS` e
:data:`ESPECIFICAS`, cada uma com o motivo. Regra ou excecao sem uso reprova.
"""
from __future__ import annotations

import inspect
import typing
from collections.abc import Callable, Iterable
from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic.fields import FieldInfo

from juscraper.schemas import PaginasMixin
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
    "data_canonica": _regra_data_canonica,
    "paginas": _regra_paginas,
    "none_usa_o_padrao": _regra_none_usa_o_padrao,
    "pesquisa_none": _regra_pesquisa_none,
}

#: Assinatura mais larga que um ``Literal`` do schema: aceita, alem dos valores
#: dele, o que o pipeline converte antes do pydantic. Precisa continuar restrita
#: a ``Literal`` (mais ``None``/``bool``), nunca ``str`` ou ``int`` livres.
AMPLIADOS: dict[tuple[str, str], str] = {
    ("tjgo", "id_serventia_subtipo"): "int, que o BeforeValidator do schema converte em str",
    ("tjrj", "competencia"): "int, que o field_validator do schema converte em str",
    ("tjrj", "origem"): "int, que o field_validator do schema converte em str",
}

#: Anotacao propria de um campo, fora das regras: ``(sigla, campo) -> (anotacao, motivo)``.
ESPECIFICAS: dict[tuple[str, str], tuple[object, str]] = {
    ("tse", "codigos_decisao"): (
        Iterable[int | np.integer | float | str],
        "a assinatura anota os códigos válidos (o float de valor inteiro é o código lido de CSV com "
        "célula vazia); o schema guarda a coleção como lista e não confere os "
        "itens, porque o código inválido (célula vazia) vira linha entrada_invalida, sem erro",
    ),
    ("stm", "acordaos"): (
        pd.DataFrame | str | Iterable[str],
        "o field_validator do schema converte o DataFrame do cjsg, a lista de ids ou um id só na lista de "
        "AcordaoComModais",
    ),
    ("stm", "id_processo"): (
        str | Iterable[str | None],
        "um id ou a coluna id_processo de listar_processos; o schema guarda a coleção como lista e não "
        "confere os itens, porque o id inválido (a célula vazia de um eletrônico) vira linha entrada_invalida",
    ),
    ("stm", "id_sessao"): (
        str | Iterable[str | None],
        "um id ou a coluna id_sessao de listar_sessoes; o schema guarda a coleção como lista e não "
        "confere os itens, porque o id fora da forma do eproc vira linha entrada_invalida",
    ),
    ("tjrs", "secao"): (
        str | None,
        'texto livre: o schema ignora caixa, acento e espacos ("Cível" vira "civel") '
        "antes de comparar com o Literal",
    ),
    ("tjsp", "id_cnj"): (
        str | Iterable[str],
        "um CNJ ou qualquer coleção; o field_validator do schema guarda a coleção como lista e não confere os "
        "itens, porque o CNJ inválido (a célula vazia) vira linha entrada_invalida",
    ),
}


def _aceita_none(anotacao: object) -> bool:
    return anotacao is None or type(None) in typing.get_args(anotacao)


def _valores_literal(anotacao: object) -> set[object]:
    if typing.get_origin(anotacao) is typing.Literal:
        return set(typing.get_args(anotacao))
    return {valor for arg in typing.get_args(anotacao) for valor in _valores_literal(arg)}


def _tipos_livres(anotacao: object) -> set[object]:
    """Tipos da anotacao fora de ``Literal`` (``str`` em ``str | None``)."""
    if typing.get_origin(anotacao) is typing.Literal:
        return set()
    args = typing.get_args(anotacao)
    if not args:
        return {anotacao}
    return {tipo for arg in args for tipo in _tipos_livres(arg)}


def _esperada(caso: Caso) -> tuple[str, object]:
    """Origem (regra, excecao ou ``"schema"``) e anotacao esperada na assinatura.

    Em :data:`AMPLIADOS`, nao ha anotacao exata: :func:`_confere_ampliado` confere a forma.
    """
    if (caso.sigla, caso.campo) in AMPLIADOS:
        return "AMPLIADOS", None
    if (caso.sigla, caso.campo) in ESPECIFICAS:
        return "ESPECIFICAS", ESPECIFICAS[caso.sigla, caso.campo][0]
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
    assert len(CASOS) > 400
    assert sum(1 for caso in CASOS if _valores_literal(caso.info.annotation)) > 40


def test_excecoes_existem():
    """Excecao sem caso correspondente esta obsoleta: remova-a."""
    existentes = {(caso.sigla, caso.campo) for caso in CASOS}
    assert not (AMPLIADOS.keys() | ESPECIFICAS.keys()) - existentes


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
    if origem == "AMPLIADOS":
        _confere_ampliado(local, anotacao, anotacao_schema)
        return
    assert anotacao == esperada, (
        f"{local} esta anotado como {anotacao}, mas o esperado ({origem}) e {esperada}; "
        f"o schema declara {anotacao_schema}. Use na assinatura o tipo do schema, ou "
        "registre a diferenca numa regra ou excecao deste arquivo, com o motivo."
    )


def _confere_ampliado(local: str, anotacao: object, anotacao_schema: object) -> None:
    assert anotacao != anotacao_schema, f"{local} ja bate com o schema: remova-o de AMPLIADOS."
    valores_schema = _valores_literal(anotacao_schema)
    valores = _valores_literal(anotacao)
    assert valores_schema, f"{local} nao e Literal no schema: tire-o de AMPLIADOS."
    faltam = valores_schema - valores
    assert not faltam, f"{local} nao aceita {faltam}, que o schema aceita."
    livres = _tipos_livres(anotacao) - {type(None), bool}
    assert not livres, f"{local} aceita {livres} livre; restrinja a valores Literal."
    # Assinatura com codigos em ``int`` (que o schema converte em ``str``) repete todos eles.
    if any(type(valor) is int for valor in valores):
        sem_int = {v for v in valores_schema if isinstance(v, str) and v.isdigit() and int(v) not in valores}
        assert not sem_int, f"{local} nao aceita em int os codigos {sem_int}, que o schema aceita em str."
