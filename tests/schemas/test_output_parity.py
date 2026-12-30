"""Paridade entre campos declarados no Output schema e chaves do parser.

Para cada endpoint mapeado em :data:`tests.schemas._registro.OUTPUT_SCHEMAS`
(tribunais e agregadores), o teste carrega o **source dos modulos de parser**
do raspador e verifica que todo campo proprio do Output aparece como string
literal no parser — ``"campo"`` ou ``'campo'``. Busca por substring (nao AST)
e deliberada: pega chaves em dicts literais, listas de whitelist (ex.
``_MAIN_FIELDS``), dicts de rename (ex. ``_FIELD_RENAMES``) e docstrings
que mencionam colunas — tudo que indica que o parser "fala" daquele
campo.

Campo proprio e o que o Output declara sem herdar de uma base contratual
(:data:`BASES_CONTRATUAIS`: :class:`OutputCJSGBase`,
:class:`OutputCnjConsultaBase` e os mixins de Output). So entram na conta as
bases que estao no MRO do Output: um Output que declara ``relator`` por conta
propria, sem o mixin, tem ``relator`` conferido.

Nos downloads em lote, cujo Output herda o do ``cjsg``/``cjpg`` de entrada,
tambem nao contam os campos herdados de outro Output mapeado: sao conferidos no
endpoint dele. As colunas que o lote acrescenta (o caminho e ``motivo_falha``)
saem do :class:`~juscraper.utils.lote.DownloadEmLote` que o metodo usa, e nao de
string literal no parser.

Endpoints sem campo proprio ficam fora da parametrizacao; endpoints cujo
parser nao nomeia as colunas no source ficam em :data:`SKIP_REASONS`, e um
teste de orfaos cobra a remocao da entrada quando ela deixa de ser necessaria.

A direcao oposta (coluna entregue que o Output nao declara) e conferida sobre
os samples reais em :mod:`tests.schemas.test_output_columns`.
"""
from __future__ import annotations

import importlib
import importlib.util
import inspect
import typing

import pandas as pd
import pytest
from pydantic import BaseModel

from juscraper.core.failures import COLUNA_MOTIVO_FALHA
from juscraper.schemas.cjsg import OutputCJSGBase
from juscraper.schemas.consulta import OutputCnjConsultaBase, OutputVinculos
from juscraper.schemas.mixins import OutputDataPublicacaoMixin, OutputRelatoriaMixin
from tests.schemas._registro import (
    INPUT_SCHEMAS,
    OUTPUT_SCHEMAS,
    SchemaMapeado,
    lote_do_endpoint,
    metodos_publicos,
    resolve,
    schemas_mapeados,
)

#: Bases cujos campos sao contrato universal: o parser concreto nao precisa
#: nomea-los (a garantia e estrutural). Os mixins foram promovidos por
#: evidencia (>=10 e >=9 parsers) e auditados caso a caso na subida.
BASES_CONTRATUAIS: tuple[type[BaseModel], ...] = (
    OutputCJSGBase,
    OutputCnjConsultaBase,
    OutputRelatoriaMixin,
    OutputDataPublicacaoMixin,
    # As colunas saem deste schema (``utils/vinculos.py::tabela_de_vinculos``), e nao de cada parser.
    OutputVinculos,
)

PARES = schemas_mapeados(OUTPUT_SCHEMAS)
PARES_POR_CHAVE = {(par.sigla, par.endpoint): par for par in PARES}
OUTPUTS_MAPEADOS = tuple(dict.fromkeys(resolve(*entrada) for entrada in OUTPUT_SCHEMAS.values()))


def _colunas_do_lote(par: SchemaMapeado) -> set[str]:
    """Colunas que :func:`~juscraper.utils.lote.baixar_em_lote` acrescenta; vazio fora do download em lote."""
    lote = lote_do_endpoint(par.raspador, par.endpoint)
    return {lote.coluna_caminho, COLUNA_MOTIVO_FALHA} if lote else set()


# Passthrough: nao da para detectar campos por substring no source.
SKIP_REASONS: dict[tuple[str, str], str] = {
    # STF: parser renomeia 6 chaves e repassa o resto do _source da API.
    ("stf", "listar_decisoes"): "STF parser e passthrough do _source — extra=allow e o contrato",
}


#: Modulos de familia, alem do ``parse``, que acrescentam colunas do Output ao
#: DataFrame do metodo composto. Motivo no comentario de cada entrada.
MODULOS_DA_FAMILIA: dict[str, tuple[str, ...]] = {
    # ``pecas``, ``pecas_falhas`` e ``motivo_falha`` do cpopg/cposg (TRF1, TRF3).
    "_pje_api": ("base",),
    # O parser do TRF2 e do TRF4; o ``parse`` da familia le um resultado, com os rotulos de cada tribunal.
    "_eproc": ("trf_parse",),
}

#: Modulos do pacote do raspador, alem dos candidatos de sempre, com o parser de outra pagina do mesmo endpoint.
MODULOS_DO_RASPADOR: dict[str, tuple[str, ...]] = {
    "cnj": ("justica_em_numeros", "atos_parse"),
    # As listas do TJMG que nao sao a de acordaos: ``cjsg(base=...)`` e ``cjpg``.
    "tjmg": ("decisoes_parse",),
}


def _parser_sources(par: SchemaMapeado) -> str:
    """Concatena o source dos modulos de parser que existem para ``par``.

    Candidatos, no pacote do raspador (``juscraper.courts.<sigla>`` ou
    ``juscraper.aggregators.<sigla>``) e em cada pacote de familia
    (``_esaj``, ``_trf``, ``_pdpj_sso``...) do MRO do raspador:

    - ``<pacote>.parse`` (convencao #84)
    - ``<pacote>.<endpoint>_parse`` (ex.: ``cjsg_parse`` do TJSP, ``cjpg_parse`` do eSAJ)
    - ``<pacote>.client``, so no pacote do raspador (parser como metodo)
    - ``<pacote>.linhas``, so no pacote do raspador (as linhas montadas fora do
      client, como no PDPJ e no JusBR)
    - ``<pacote>.<X>`` do endpoint ``baixar_<X>``, ``listar_<X>`` ou
      ``consultar_<X>``, so no pacote do raspador (``stm.modais``, de ``baixar_modais``)
    - ``<subpacote>.parse`` de cada subpacote do raspador no MRO dele (o
      ``tjsp.eproc``, outra fonte do mesmo tribunal)
    - os modulos de :data:`MODULOS_DO_RASPADOR`
    - os modulos de :data:`MODULOS_DA_FAMILIA`, que acrescentam colunas fora
      do parser
    - ``<familia>.parse`` do pacote de familia em que o Output mora, para o
      raspador que delega o endpoint a outro, sem herdar dele (o ``cpopg`` do
      TJPE, que segue o ``OutputCpopgTRF`` de ``_trf``)

    Modulo inexistente fica de fora pelo ``find_spec``; erro ao importar ou ao
    ler o source de um modulo existente falha o teste.
    """
    pacote = par.raspador.__module__.rpartition(".")[0]
    candidatos = [f"{pacote}.parse", f"{pacote}.{par.endpoint}_parse", f"{pacote}.client", f"{pacote}.linhas"]
    candidatos += [f"{pacote}.{modulo}" for modulo in MODULOS_DO_RASPADOR.get(par.sigla, ())]
    if par.endpoint.startswith("baixar_"):
        candidatos.append(f"{pacote}.{par.endpoint.removeprefix('baixar_')}")
    if par.endpoint.startswith("listar_"):
        candidatos.append(f"{pacote}.{par.endpoint.removeprefix('listar_')}")
    if par.endpoint.startswith("consultar_"):
        candidatos.append(f"{pacote}.{par.endpoint.removeprefix('consultar_')}")
    for cls in (*par.raspador.__mro__, par.schema):
        familia = cls.__module__.rpartition(".")[0]
        if familia.startswith(f"{pacote}."):
            candidatos.append(f"{familia}.parse")
        if familia.rpartition(".")[2].startswith("_"):
            nome = familia.rpartition(".")[2]
            candidatos += [f"{familia}.parse", f"{familia}.{par.endpoint}_parse"]
            candidatos += [f"{familia}.{modulo}" for modulo in MODULOS_DA_FAMILIA.get(nome, ())]
    return "\n".join(
        inspect.getsource(importlib.import_module(modulo))
        for modulo in dict.fromkeys(candidatos)
        if importlib.util.find_spec(modulo) is not None
    )


def _own_fields(par: SchemaMapeado) -> set[str]:
    """Campos do Output menos os das bases contratuais no seu MRO e, no lote, os do Output da tabela de entrada."""
    descontadas = BASES_CONTRATUAIS + (OUTPUTS_MAPEADOS if _colunas_do_lote(par) else ())
    herdados = {nome for base in par.schema.__mro__ if base in descontadas for nome in base.model_fields}
    return set(par.schema.model_fields) - herdados


def _faltando(par: SchemaMapeado) -> list[str]:
    source = _parser_sources(par)
    assert source, f"nenhum modulo de parser encontrado para {par.id}"
    do_lote = _colunas_do_lote(par)
    return sorted(
        campo for campo in _own_fields(par)
        if campo not in do_lote and f'"{campo}"' not in source and f"'{campo}'" not in source
    )


# Outputs sem campos proprios nao tem o que conferir no parser.
CASOS = [pytest.param(par, id=par.id) for par in PARES if _own_fields(par)]


@pytest.mark.parametrize("par", CASOS)
def test_output_fields_appear_in_parser_source(par: SchemaMapeado):
    """Cada campo proprio do Output aparece como string literal no source do parser."""
    reason = SKIP_REASONS.get((par.sigla, par.endpoint))
    if reason:
        pytest.skip(reason)

    missing = _faltando(par)
    assert not missing, (
        f"{par.classe} declara campos que nao aparecem em nenhum parser de {par.sigla}: "
        f"{missing}. Possivel drift: Output foi inchado alem do que o "
        "parser entrega, ou o parser foi alterado e o Output nao acompanhou."
    )


def test_skips_ainda_sao_necessarios():
    """Entrada de SKIP_REASONS e endpoint mapeado cuja conferencia ainda falharia; senao e orfa."""
    sem_mapa = sorted(SKIP_REASONS.keys() - PARES_POR_CHAVE.keys())
    assert not sem_mapa, f"SKIP_REASONS para endpoint sem Output mapeado: {sem_mapa}"
    # Sem campo proprio, ``_faltando`` tambem devolve ``[]``.
    desnecessarios = sorted(chave for chave in SKIP_REASONS if not _faltando(PARES_POR_CHAVE[chave]))
    assert not desnecessarios, (
        f"Remova de SKIP_REASONS (a conferencia ja passa ou nao ha campo proprio): {desnecessarios}"
    )


def _tem_dataframe(tipo: object) -> bool:
    """``pd.DataFrame`` na anotacao, tambem em uniao (``DataFrame | int``) ou ``dict[str, DataFrame]``."""
    return tipo is pd.DataFrame or any(map(_tem_dataframe, typing.get_args(tipo)))


def _anota_dataframe(metodo: object) -> bool:
    """O retorno anotado de ``metodo`` tem DataFrame; sem anotacao, ``False``."""
    return _tem_dataframe(typing.get_type_hints(metodo).get("return"))


def test_output_mapeado_para_endpoint_que_devolve_dataframe():
    """Endpoint com Input tem Output mapeado se, e so se, devolve DataFrame.

    Os demais (autenticacao, que devolve ``bool``; ``cjsg_ementa`` do TJTO,
    que devolve ``dict``) nao tem colunas a descrever.
    """
    devolvem_dataframe = {
        (par.sigla, par.endpoint)
        for par in schemas_mapeados(INPUT_SCHEMAS)
        if _anota_dataframe(getattr(par.raspador, par.endpoint))
    }
    sem_output = sorted(devolvem_dataframe - OUTPUT_SCHEMAS.keys())
    assert not sem_output, f"Endpoints que devolvem DataFrame sem Output mapeado: {sem_output}"
    sobrando = sorted(OUTPUT_SCHEMAS.keys() - devolvem_dataframe)
    assert not sobrando, f"Output mapeado para endpoint sem Input ou que nao devolve DataFrame: {sobrando}"


def test_parse_anota_dataframe_como_o_endpoint():
    """O ``<endpoint>_parse`` publico de endpoint com Output mapeado anota DataFrame no retorno.

    Sem anotacao, o mypy e o editor de quem usa o pacote (``py.typed``) veem
    ``Any``. O ``<endpoint>_download`` fica de fora: devolve o bruto que o
    ``_parse`` le (caminho, lista de paginas ou de respostas), nao a tabela.

    O ruff nao basta: nos pacotes de familia (``_esaj``, ``_trf``) o metodo
    publico conta como privado (ANN202, e nao ANN201), e o lint so cobra
    que haja anotacao, nao que ela seja DataFrame.
    """
    divergentes = {
        (par.sigla, par.endpoint)
        for par in PARES
        if f"{par.endpoint}_parse" in metodos_publicos(par.raspador)
        and not _anota_dataframe(getattr(par.raspador, f"{par.endpoint}_parse"))
    }
    assert not divergentes, f"_parse sem DataFrame na anotacao de retorno: {sorted(divergentes)}"
