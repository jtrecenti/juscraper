"""Parametro explicito do metodo publico tem a anotacao do campo do schema.

Para cada par (schema ``Input*`` mapeado em
:mod:`tests.schemas._registro`, metodo publico ``<endpoint>`` ou
``<endpoint>_download``), todo campo do schema que e parametro explicito do
metodo precisa ter na assinatura a anotacao do schema
(``model_fields[campo].annotation``). Sem isso, o editor e o mypy do usuario
aceitam o que o pydantic recusa (``tipo_decisao="acordao"``) ou recusam o que
funciona.

A assinatura so difere do schema quando o pipeline aceita mais do que o schema
declara, porque converte o valor antes do pydantic. O tipo de entrada vem do
proprio campo (``json_schema_input_type``, como a data de :data:`DataConvertida`,
que aceita ``date``), sem lista de nomes aqui. As demais diferencas sao regras
por categoria (:data:`REGRAS`). Os filtros em ``**kwargs`` são conferidos em
``test_docstring_parity``.
"""
from __future__ import annotations

import inspect
import typing
from collections.abc import Callable, Iterable
from datetime import date

import numpy as np
import pytest
from pydantic import BaseModel
from pydantic.fields import FieldInfo

from juscraper.schemas import DataConvertida, PaginasMixin
from juscraper.schemas.lote import IdsDoLote
from juscraper.utils.params import DATE_CANONICAL
from tests.schemas._filtros_docs import filtros
from tests.schemas._registro import is_stub, raspadores, schemas_mapeados


class Caso(typing.NamedTuple):
    schema: type[BaseModel]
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


def _regra_entrada_declarada(caso: Caso) -> object:
    """Campo que declara o tipo de entrada no schema anota esse tipo, e não a anotação.

    É o ``json_schema_input_type`` do validador do campo (:data:`DataConvertida`: ``str | date | None``,
    porque o pipeline converte ``date`` antes do pydantic) ou o ``None`` de :data:`NoneUsaOPadrao`, lidos
    por ``tipo_de_entrada`` de ``docs/_filtros.py``, o mesmo que a página de filtros e a docstring usam.
    """
    entrada = filtros.tipo_de_entrada(caso.schema, caso.campo)
    return None if entrada == caso.info.annotation else entrada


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
    "entrada_declarada": _regra_entrada_declarada,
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
                Caso(schema, par.sigla, nome, campo, metodo, info, parametros[campo])
                for campo, info in schema.model_fields.items()
                if campo in parametros
            )
    return casos


CASOS = _casos()


def test_ha_parametros_explicitos_com_campo_no_schema():
    # Cada raspador com schema tem pelo menos um parâmetro conferido.
    assert {c.sigla for c in CASOS} == {par.sigla for par in schemas_mapeados()}
    assert any(typing.get_origin(c.info.annotation) is typing.Literal for c in CASOS)
    # Data explicita na assinatura (TJTO): a anotacao do metodo aceita ``date``.
    assert any(c.campo == "data_julgamento_inicio" and date in typing.get_args(_esperada(c)[1]) for c in CASOS)


def _aceita_date(entrada: object) -> bool:
    return entrada is date or date in typing.get_args(entrada)


def _datas_canonicas_sem_date(schemas: Iterable[type[BaseModel]]) -> list[str]:
    return [
        f"{schema.__name__}.{campo}"
        for schema in schemas
        for campo in DATE_CANONICAL
        if campo in schema.model_fields and not _aceita_date(filtros.tipo_de_entrada(schema, campo))
    ]


def test_toda_data_que_o_pipeline_converte_aceita_date_no_schema():
    """Campo com nome de ``DATE_CANONICAL`` (que ``normalize_datas`` converte) declara ``date`` na entrada.

    Sem :data:`DataConvertida`, a assinatura e a docstring ficariam com ``str | None`` e o mypy do
    usuario reprovaria ``date`` que o pipeline aceita. Os campos de data com outro nome
    (``data_juntada_*``, ``data_ajuizamento_*``) nao entram aqui: ``test_assinatura_anota_o_tipo_do_schema``
    confere o que declaram.
    """
    assert not _datas_canonicas_sem_date({par.schema for par in schemas_mapeados()})


class _DataSemConvertida(BaseModel):
    data_julgamento_inicio: str | None = None


class _DataConvertidaForaDaLista(BaseModel):
    data_distribuicao: DataConvertida = None


def test_a_regra_reprova_os_dois_desvios_que_a_lista_de_nomes_deixava_passar():
    """Prova de mutacao: a regra antiga (``campo in DATE_CANONICAL``) aprovava os dois casos.

    1. Campo de ``DATE_CANONICAL`` sem ``DataConvertida``: o pipeline aceita ``date`` e o schema nao diz.
    2. Campo ``DataConvertida`` de nome fora de ``DATE_CANONICAL``, com a assinatura sem ``date``.
    """
    assert _datas_canonicas_sem_date([_DataSemConvertida]) == ["_DataSemConvertida.data_julgamento_inicio"]

    def metodo(data_distribuicao: str | None = None) -> None: ...

    caso = Caso(
        _DataConvertidaForaDaLista, "x", "m", "data_distribuicao", metodo,
        _DataConvertidaForaDaLista.model_fields["data_distribuicao"],
        inspect.signature(metodo).parameters["data_distribuicao"],
    )
    assert caso.campo not in DATE_CANONICAL  # a regra antiga nao olhava este campo
    assert _esperada(caso) == ("entrada_declarada", str | date | None)
    assert typing.get_type_hints(metodo)["data_distribuicao"] != _esperada(caso)[1]


def test_toda_data_canonica_dos_metodos_tem_o_campo_no_schema():
    """Parametro de ``DATE_CANONICAL`` de qualquer metodo publico e conferido pela regra do schema.

    Sem o campo no schema (metodo fora do registro, ``_download`` sem o campo), a assinatura ficaria
    sem ninguem que confira o ``date`` que o pipeline aceita.
    """
    conferidos = {(c.sigla, c.metodo_nome, c.campo) for c in CASOS}
    soltos = [
        f"{sigla}.{nome}({parametro})"
        for sigla, cls in raspadores().items()
        for nome, metodo in inspect.getmembers(cls, inspect.isfunction)
        if not nome.startswith("_")
        for parametro in DATE_CANONICAL
        if parametro in inspect.signature(metodo).parameters and (sigla, nome, parametro) not in conferidos
    ]
    assert not soltos, f"parametro de data canonica sem campo no schema: {soltos}"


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
