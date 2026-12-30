"""Rede de seguranca contra drift de nomes canonicos e tipos de campo.

Dois enforcamentos em schemas concretos Input/Output (mapeados em
:mod:`tests.schemas._registro`):

1. **Tipos consistentes para nomes canonicos** — um campo cujo nome
   coincide com um campo das bases/mixins deve ter o mesmo tipo
   declarado. Input e Output tem palettes separadas (p.ex. ``id_cnj``
   e ``str | list[str]`` no Input, ``str`` no Output).

2. **Nomes deprecados são proibidos** em schemas novos. A constante
   ``DEPRECATED_SYNONYMS`` mapeia as substituições; declarar um desses
   nomes em schema novo reintroduz a divergência e quebra o teste.

:data:`TYPE_GRACE_PERIOD` documenta as excecoes de tipo conhecidas,
cada uma com o motivo, como as linhas da Corte IDH no TJPR, que saem sem
``processo`` (permanente, imposta pela fonte); a que ja nao diverge reprova. O campo de Input com
:class:`~juscraper.schemas.lote.IdsDoLote` (a coleção de ids de um lote,
guardada sem conferir os itens) fica fora do tipo canonico, sem excecao.
"""
from __future__ import annotations

from functools import cache

import pytest
from pydantic import BaseModel

from juscraper.schemas import (
    CnjInputBase,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    OutputCnjConsultaBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    SearchBase,
)
from juscraper.schemas.lote import IdsDoLote
from tests._tooling import exigir_sem_sobra
from tests.schemas._canonical_types import DEPRECATED_SYNONYMS
from tests.schemas._registro import INPUT_SCHEMAS, OUTPUT_SCHEMAS, SchemaMapeado, schemas_mapeados

# Fonte da verdade Input: bases/mixins que concretos de Input podem
# herdar/redeclarar. Cada campo declarado aqui fixa o tipo canonico.
_INPUT_BASES = (
    SearchBase,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    CnjInputBase,
)

# Fonte da verdade Output: bases/mixins de Output.
_OUTPUT_BASES = (
    OutputCJSGBase,
    OutputRelatoriaMixin,
    OutputDataPublicacaoMixin,
    OutputCnjConsultaBase,
)


def _collect(bases):
    out: dict[str, object] = {}
    for base in bases:
        for field_name, info in base.model_fields.items():
            out[field_name] = info.annotation
    return out


CANONICAL_INPUT_TYPES = _collect(_INPUT_BASES)
CANONICAL_OUTPUT_TYPES = _collect(_OUTPUT_BASES)


# Excecoes de tipo keyed por (nome_da_classe, nome_do_campo). Documentam
# divergencias conhecidas e o motivo; a entrada cujo campo ja tem o tipo
# canonico reprova. Entradas permanentes, impostas pela fonte, dizem isso no comentario.
TYPE_GRACE_PERIOD: dict[tuple[str, str], str] = {
    # Com ``incluir_corte_idh=True``, as linhas da Corte IDH saem sem
    # processo: o portal nao tem numero para esses casos. Excecao permanente.
    (
        "OutputCJSGTJPR",
        "processo",
    ): "TJPR: linhas da Corte IDH (incluir_corte_idh=True) nao tem processo",
    # A mesma tabela, com o arquivo de cada linha.
    ("OutputBaixarAcordaosTJPR", "processo"): "TJPR: as linhas da Corte IDH do cjsg nao tem processo",
    # A sessao cuja pauta falhou sai numa linha so com id_sessao e motivo_falha:
    # a falha vem antes de saber os processos. Excecao permanente.
    ("OutputPautasSTM", "processo"): "STM: a linha da pauta que falhou nao tem processo",
    # A célula vazia da coleção de ``id_cnj`` vira a linha ``entrada_invalida``
    # com ``processo=None``: não há número a repetir. Exceção permanente, como
    # ``OutputCnjConsultaBase.id_cnj``.
    **{
        (classe, "processo"): "a linha entrada_invalida da célula vazia não tem processo"
        for classe in (
            "OutputCPOPGEsaj",
            "OutputCPOPGJusBR",
            "OutputCPOSGEsaj",
            "OutputCpopgPdpj",
            "OutputExistePdpj",
            "OutputDocumentosPdpj",
            "OutputMovimentosPdpj",
            "OutputPartesPdpj",
            "OutputListarPecasSTF",
            "OutputConsultarProcessosSTF",
            "OutputBaixarPecasSTF",
        )
    },
}


def _is_output(class_name: str) -> bool:
    return class_name.startswith("Output")


def _all_schema_cases():
    """Toda classe Input + Output mapeada, sem repetir as compartilhadas (id da primeira entrada)."""
    primeira: dict[type[BaseModel], SchemaMapeado] = {}
    for mapping in (INPUT_SCHEMAS, OUTPUT_SCHEMAS):
        for par in schemas_mapeados(mapping):
            primeira.setdefault(par.schema, par)
    return [pytest.param(par, id=f"{par.id}.{par.classe}") for par in primeira.values()]


SCHEMA_CASES = _all_schema_cases()


def _divergencias(par: SchemaMapeado) -> dict[str, str]:
    """Campo com nome canonico e tipo diferente do da base/mixin -> o que diverge, com ou sem excecao."""
    palette = CANONICAL_OUTPUT_TYPES if _is_output(par.classe) else CANONICAL_INPUT_TYPES
    return {
        name: f"{name}: declarado como {info.annotation!r}, canonico e {palette[name]!r}"
        for name, info in par.schema.model_fields.items()
        if name in palette and IdsDoLote.no_campo(info) is None and info.annotation != palette[name]
    }


@pytest.mark.parametrize("par", SCHEMA_CASES)
def test_canonical_field_types_are_consistent(par: SchemaMapeado):
    """Campos com nome canonico carregam o tipo declarado na base/mixin.

    Input e Output tem palettes separadas: um campo ``id_cnj`` num Input
    segue ``CnjInputBase`` (``str | list[str]``); num Output segue
    ``OutputCnjConsultaBase`` (``str``).
    """
    divergencias = [
        texto for name, texto in _divergencias(par).items() if (par.classe, name) not in TYPE_GRACE_PERIOD
    ]
    if divergencias:
        items = "\n * ".join(divergencias)
        pytest.fail(
            f"{par.classe} diverge do tipo canonico (fonte: bases/mixins em "
            f"juscraper.schemas):\n * {items}"
        )


@pytest.mark.parametrize("par", SCHEMA_CASES)
def test_no_deprecated_synonyms_in_schemas(par: SchemaMapeado):
    """Rejeita nomes de DEPRECATED_SYNONYMS em qualquer schema mapeado."""
    schema_cls, class_name = par.schema, par.classe
    proibidos = [
        f"{name} (use {DEPRECATED_SYNONYMS[name]})"
        for name in schema_cls.model_fields
        if name in DEPRECATED_SYNONYMS
    ]
    if proibidos:
        items = "\n * ".join(proibidos)
        pytest.fail(
            f"{class_name} declara sinonimo deprecado:\n * {items}\n"
            "Use o nome canônico indicado entre parênteses (DEPRECATED_SYNONYMS)."
        )


@cache
def _divergentes() -> set[tuple[str, str]]:
    """``(classe, campo)`` de cada campo que diverge do tipo canonico, nos schemas mapeados."""
    return {(par.values[0].classe, name) for par in SCHEMA_CASES for name in _divergencias(par.values[0])}


def test_grace_period_exceptions_are_still_needed():
    """Cada excecao de TYPE_GRACE_PERIOD ainda diverge do tipo canonico no schema que referencia.

    Impede que a lista cresca silenciosamente: quando a correcao entra (o
    campo passa ao tipo canonico, ou sai do schema, ou o schema sai dos
    mapas), a entrada precisa sair daqui junto.
    """
    exigir_sem_sobra("TYPE_GRACE_PERIOD", TYPE_GRACE_PERIOD, _divergentes())


def test_grace_period_reprova_campo_que_ja_tem_o_tipo_canonico():
    """O TJRN declara ``data_publicacao`` pelo mixin: a excecao para ele ja nao vale."""
    excecoes = [*TYPE_GRACE_PERIOD, ("OutputCJSGTJRN", "data_publicacao")]
    with pytest.raises(AssertionError, match="OutputCJSGTJRN"):
        exigir_sem_sobra("TYPE_GRACE_PERIOD", excecoes, _divergentes())
