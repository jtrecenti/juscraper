"""Colunas que os parsers entregam sobre os samples reais (#12, #717).

:mod:`tests.schemas.test_canonical_types` e :mod:`tests.schemas.test_output_parity`
olham só os campos **declarados** nos ``Output*`` e o código-fonte do parser.
Como os ``Output*`` têm ``extra="allow"``, uma coluna que o parser entrega sem
declarar passa pelos dois: foi assim que ``relatora`` (``cjsg`` do eSAJ, #717)
e ``magistrado`` (``cjpg`` do eSAJ) escaparam, embora ``magistrado`` já
estivesse em :data:`DEPRECATED_SYNONYMS`. Os parsers que montam a chave a
partir do rótulo do HTML (eSAJ) ou repassam o JSON da API nem passam pela
conferência por substring de ``test_output_parity``.

Aqui, o parser público de cada endpoint de
:data:`tests.schemas._registro.OUTPUT_SCHEMAS` roda sobre os arquivos de
``tests/<sigla>/samples/<pasta>/``, e as colunas **efetivamente entregues**
passam por três conferências:

1. Nenhuma coluna tem nome de :data:`DEPRECATED_SYNONYMS` (todos os endpoints).
2. Toda coluna está declarada no ``Output*`` do endpoint, ou em
   :data:`AUXILIARES_NAO_DECLARADAS` com motivo. Coluna com ``_`` inicial
   (``_raw``, ``_version_``) fica de fora: o pydantic nao aceita campo assim, e
   ela so guarda o item bruto do backend. Os endpoints de
   :data:`SO_NOMES_DEPRECADOS`, que repassam o JSON do backend, ficam só com a
   conferência 1: lá ``extra="allow"`` é o contrato e declarar cada chave da API
   não traria garantia.
3. Todo campo obrigatório do ``Output*`` sai em algum sample (todos os
   endpoints). Nos de :data:`SO_NOMES_DEPRECADOS`, é a conferência do pivot:
   o ``Output`` do ``cpopg`` do eSAJ e do ``cposg`` do TJSP declarava
   ``id_cnj``, que nenhum dos dois entrega.

A conferência 2 pega o sinônimo que ainda não está na lista: um rótulo novo
do portal que vira coluna nova falha o teste até alguém declará-la ou
renomeá-la para o nome canônico.

Todo arquivo da pasta é lido, qualquer que seja a extensão, e sample novo entra
sozinho. Arquivo que não é página de resultado (formulário, captcha, script,
resposta de outro endpoint) ou que foi escrito à mão com rótulos inventados vai
em ``Leitura.ignorar`` com motivo; arquivo que o parser não lê e não está ali
reprova o teste.

Página de recusa, bloqueio ou erro do portal fica em ``Leitura.ignorar`` com
motivo que termina em :data:`PARSER_LEVANTA`, e
``test_pagina_de_erro_levanta_no_parser`` confere que o parser público levanta
sobre ela (ou, nos endpoints com uma linha por processo, a marca como falha da
linha, com aviso) em vez de devolver busca vazia. A que nunca chega ao parser
diz por quê ("não chega ao parser").

Sinônimo deprecado que ainda sai do parser fica em :data:`SINONIMOS_TOLERADOS`,
com o PR que o renomeia ou a decisão de API pendente; o teste de órfãos cobra
a remoção da entrada quando a coluna some dos samples.
"""
from __future__ import annotations

import fnmatch
import json
import re
import warnings
from collections.abc import Callable, Mapping
from functools import cache
from typing import Any

import pandas as pd
import pytest

import juscraper as jus
from juscraper.core.failures import MOTIVOS_FALHA
from tests.schemas._canonical_types import DEPRECATED_SYNONYMS
from tests.schemas._output_columns import (
    CASOS,
    LEITURAS,
    PARSER_LEVANTA,
    SO_NOMES_DEPRECADOS,
    Leitura,
    _parser,
    _pasta,
    resultados_lidos,
)
from tests.schemas._registro import OUTPUT_SCHEMAS, lote_do_endpoint, raspadores, resolve

#: Download em lote cujo método de um documento não sai de tirar o "s" da segunda palavra.
_SINGULAR_IRREGULAR = {"baixar_inteiros_teores": "baixar_inteiro_teor"}


def _lote(tribunal: str, origem: str, metodo: str) -> Leitura:
    """O download em lote ``metodo`` sobre as linhas que o ``origem`` (cjsg, cjpg) lê dos samples dele.

    Só o download de cada documento (``metodo`` com o substantivo no singular:
    ``baixar_acordaos_por_processo`` vira ``baixar_acordao_por_processo``) é
    trocado por um caminho fixo: as colunas saem do método público, com a tabela de entrada,
    o caminho e ``motivo_falha``. Página que o ``origem`` lê sem linhas
    (busca vazia, formulário) chega ao lote como tabela ``(0, 0)`` e sai só com essas duas colunas.
    """
    leitura = LEITURAS[(tribunal, origem)]

    def baixar(*entrada: Any) -> pd.DataFrame:
        raspador = jus.scraper(tribunal)
        tabela = pd.DataFrame((leitura.parser or getattr(raspador, f"{origem}_parse"))(*entrada))
        verbo, plural, *resto = metodo.split("_")
        singular = _SINGULAR_IRREGULAR.get(metodo, "_".join([verbo, plural.removesuffix("s"), *resto]))
        setattr(raspador, singular, lambda *_args, **_kwargs: "documento.pdf")
        lote: pd.DataFrame = getattr(raspador, metodo)(tabela)
        return lote

    return Leitura(leitura.entrada, baixar, pasta=origem, ignorar=leitura.ignorar)


# Download em lote cuja tabela de entrada sai de um endpoint lido aqui (cjsg,
# cjpg); o de lista de códigos (TSE) fica em SEM_LEITURA.
LEITURAS |= {
    (sigla, endpoint): _lote(sigla, lote.origem, endpoint)
    for sigla, endpoint in OUTPUT_SCHEMAS
    if (lote := lote_do_endpoint(raspadores()[sigla], endpoint)) and (sigla, lote.origem) in LEITURAS
}

# Endpoints sem sample que o parser leia sozinho. Motivo obrigatório.
SEM_LEITURA: dict[tuple[str, str], str] = {
    ("jusbr", "download_documents"): "devolve texto/binário de documento, sem samples de DataFrame",
    ("pdpj", "download_documents"): "devolve texto/binário de documento, sem samples de DataFrame",
    ("pdpj", "existe"): "a linha sai do client com o booleano da resposta, sem parser; colunas fixas em pdpj/client.py",
    ("tse", "baixar_inteiros_teores"): (
        "a tabela sai da lista de códigos, sem sample de DataFrame; colunas fixas em tse/client.py, "
        "conferidas por test_output_parity e por tests/tse/test_inteiro_teor_contract.py"
    ),
    ("datajud", "contar_processos"): (
        "a linha da contagem sai do client a partir de hits.total, sem parser; colunas fixas "
        "em datajud/client.py, conferidas por test_output_parity"
    ),
}


# Colunas entregues e deliberadamente fora do Output, por endpoint. Motivo obrigatório.
_CODIGOS_TJES = "código interno do backend do TJES, ao lado do nome já declarado"
_CODIGOS_TJRS = "código interno do Solr do TJRS, ao lado do nome já declarado (docstring do Output)"
_COLUNAS_CODIGO_TJES = (
    "cd_assunto_principal", "cd_classe_judicial", "id_assunto_principal", "id_bin",
    "id_cargo_julgador", "id_classe_judicial", "id_jurisdicao", "id_localizacao",
)
_COLUNAS_CODIGO_TJRS = (
    "cod_assunto_cnj", "cod_classe_cnj", "cod_ementa", "cod_org_julg", "cod_recurso",
    "cod_redator", "cod_relator", "cod_tipo_documento", "cod_tribunal",
)
AUXILIARES_NAO_DECLARADAS: dict[tuple[str, str], dict[str, str]] = {
    ("tjes", "cjsg"): dict.fromkeys(_COLUNAS_CODIGO_TJES, _CODIGOS_TJES),
    ("tjes", "cjpg"): dict.fromkeys((*_COLUNAS_CODIGO_TJES, "id_comarca"), _CODIGOS_TJES),
    ("tjrs", "cjsg"): dict.fromkeys(_COLUNAS_CODIGO_TJRS, _CODIGOS_TJRS),
}

# Sinônimo deprecado ainda entregue: o PR que o renomeia ou o motivo de a
# exceção ser permanente. Remover a entrada junto com a correção;
# ``test_excecoes_ainda_sao_necessarias`` cobra isso.
_LISTA_DE_ASSUNTOS = "lista de assuntos do processo, não o assunto único em texto; plural deliberado"
SINONIMOS_TOLERADOS: dict[tuple[str, str, str], str] = {
    # Exceção permanente: ``assuntos`` aqui é a lista de assuntos do processo
    # (código, descrição, principal), não o filtro de busca que o #232 passou
    # ao singular nem o ``assunto`` em texto das outras saídas.
    ("trf6", "cpopg", "assuntos"): _LISTA_DE_ASSUNTOS,
    ("datajud", "listar_processos", "assuntos"): _LISTA_DE_ASSUNTOS,
    ("falcao", "listar_decisoes", "assuntos"): _LISTA_DE_ASSUNTOS,
}


def _colunas(resultado: Any) -> set[str]:
    if isinstance(resultado, pd.DataFrame):
        return set(resultado.columns)
    if isinstance(resultado, dict):
        return set().union(*(_colunas(parte) for parte in resultado.values()))
    if isinstance(resultado, list):
        return set().union(*(set(linha) for linha in resultado))
    raise TypeError(f"parser devolveu {type(resultado).__name__}, sem colunas")


@cache
def colunas_entregues(tribunal: str, endpoint: str) -> dict[str, frozenset[str]]:
    """Coluna -> arquivos de sample em que ela aparece."""
    onde: dict[str, set[str]] = {}
    for nome, resultado in resultados_lidos(tribunal, endpoint).items():
        for coluna in _colunas(resultado):
            onde.setdefault(coluna, set()).add(nome)
    return {coluna: frozenset(arquivos) for coluna, arquivos in onde.items()}


def _onde(entregues: Mapping[str, frozenset[str]], coluna: str) -> str:
    return ", ".join(sorted(entregues[coluna])[:3])


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_samples_entregam_colunas(tribunal, endpoint):
    """Algum sample lido produz colunas; senão a conferência não confere nada."""
    assert colunas_entregues(tribunal, endpoint), (
        f"{tribunal}.{endpoint}: nenhum sample lido produziu colunas."
    )


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_colunas_entregues_sem_nome_deprecado(tribunal, endpoint):
    entregues = colunas_entregues(tribunal, endpoint)
    proibidas = [
        f"{coluna} (use {DEPRECATED_SYNONYMS[coluna]}; em {_onde(entregues, coluna)})"
        for coluna in sorted(entregues)
        if coluna in DEPRECATED_SYNONYMS and (tribunal, endpoint, coluna) not in SINONIMOS_TOLERADOS
    ]
    assert not proibidas, (
        f"{tribunal}.{endpoint} entrega coluna com nome deprecado:\n * "
        + "\n * ".join(proibidas)
        + "\nRenomeie no parser (breaking change, com entrada no CHANGELOG). "
        "docs/_dev/schemas.md > Colunas entregues."
    )


def _nao_declaradas(tribunal: str, endpoint: str) -> list[str]:
    """Colunas entregues fora do Output, de AUXILIARES_NAO_DECLARADAS e de SINONIMOS_TOLERADOS.

    Coluna com ``_`` inicial nao conta: o pydantic nao aceita campo assim.
    """
    declaradas = set(resolve(*OUTPUT_SCHEMAS[(tribunal, endpoint)]).model_fields)
    auxiliares = AUXILIARES_NAO_DECLARADAS.get((tribunal, endpoint), {})
    return [
        coluna
        for coluna in sorted(colunas_entregues(tribunal, endpoint))
        if not coluna.startswith("_")
        and coluna not in declaradas
        and coluna not in auxiliares
        and (tribunal, endpoint, coluna) not in SINONIMOS_TOLERADOS
    ]


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_colunas_entregues_estao_declaradas(tribunal, endpoint):
    if (tribunal, endpoint) in SO_NOMES_DEPRECADOS:
        pytest.skip(SO_NOMES_DEPRECADOS[(tribunal, endpoint)])
    class_name = OUTPUT_SCHEMAS[(tribunal, endpoint)][1]
    entregues = colunas_entregues(tribunal, endpoint)
    fora = [
        f"{coluna} (em {_onde(entregues, coluna)})" for coluna in _nao_declaradas(tribunal, endpoint)
    ]
    assert not fora, (
        f"{tribunal}.{endpoint} entrega colunas que {class_name} não declara:\n * "
        + "\n * ".join(fora)
        + "\nSe o nome é canônico, declare o campo no Output; se é sinônimo de um "
        "nome canônico, renomeie no parser; se é auxiliar do backend, registre em "
        "AUXILIARES_NAO_DECLARADAS com o motivo. docs/_dev/schemas.md > "
        "Colunas entregues."
    )


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_campos_obrigatorios_do_output_sao_entregues(tribunal, endpoint):
    """Conferência 3: o campo obrigatório do Output sai em algum sample, também nos de SO_NOMES_DEPRECADOS."""
    output = resolve(*OUTPUT_SCHEMAS[(tribunal, endpoint)])
    entregues = colunas_entregues(tribunal, endpoint)
    faltam = [nome for nome, campo in output.model_fields.items() if campo.is_required() and nome not in entregues]
    assert not faltam, (
        f"{tribunal}.{endpoint}: {output.__name__} declara {faltam}, que nenhum sample entrega. "
        "Declare a coluna com o nome que o parser entrega ou, se o nome do Output é o certo, "
        "renomeie no parser (breaking change, com entrada no CHANGELOG). docs/_dev/schemas.md > "
        "Colunas entregues."
    )


def test_registro_cobre_todos_os_outputs():
    """Todo endpoint com Output tem leitura de samples ou motivo para não ter."""
    lidos, sem = set(LEITURAS), set(SEM_LEITURA)
    assert not lidos & sem, f"Endpoint com leitura e em SEM_LEITURA: {sorted(lidos & sem)}"
    assert lidos | sem == set(OUTPUT_SCHEMAS), (
        f"Sem leitura nem motivo: {sorted(set(OUTPUT_SCHEMAS) - lidos - sem)}; "
        f"fora de EXPECTED_*_OUTPUT_SCHEMAS: {sorted((lidos | sem) - set(OUTPUT_SCHEMAS))}"
    )


def test_excecoes_ainda_sao_necessarias():
    """Exceção que já não faz diferença nos samples é órfã: remover.

    Vale para coluna auxiliar ou sinônimo que sumiu dos samples, endpoint de
    :data:`SO_NOMES_DEPRECADOS` que já declara toda coluna entregue e padrão de
    ``Leitura.ignorar`` que não casa com nenhum arquivo da pasta.
    """
    orfas = [
        f"SO_NOMES_DEPRECADOS: {chave}" for chave in SO_NOMES_DEPRECADOS if chave not in LEITURAS
    ]
    orfas += [
        f"SO_NOMES_DEPRECADOS: {tribunal}.{endpoint} (toda coluna entregue já está declarada)"
        for tribunal, endpoint in SO_NOMES_DEPRECADOS
        if (tribunal, endpoint) in LEITURAS and not _nao_declaradas(tribunal, endpoint)
    ]
    for (tribunal, endpoint), leitura in LEITURAS.items():
        nomes = [arquivo.name for arquivo in _pasta(tribunal, endpoint, leitura).iterdir()]
        orfas += [
            f"Leitura.ignorar: {tribunal}.{endpoint} {padrao!r} (nenhum arquivo da pasta)"
            for padrao in leitura.ignorar
            if not fnmatch.filter(nomes, padrao)
        ]
    for (tribunal, endpoint), colunas in AUXILIARES_NAO_DECLARADAS.items():
        entregues = colunas_entregues(tribunal, endpoint)
        orfas += [
            f"AUXILIARES_NAO_DECLARADAS: {tribunal}.{endpoint}.{coluna}"
            for coluna in colunas if coluna not in entregues
        ]
    for tribunal, endpoint, coluna in SINONIMOS_TOLERADOS:
        if coluna not in colunas_entregues(tribunal, endpoint):
            orfas.append(f"SINONIMOS_TOLERADOS: {tribunal}.{endpoint}.{coluna}")
    assert not orfas, (
        "Exceções que já não fazem diferença nos samples (a correção provavelmente entrou; "
        "remover a entrada):\n * " + "\n * ".join(orfas)
    )


# Erro que a página de erro provoca no código ou na leitura, e não a recusa deliberada do parser.
_ERROS_DE_PROGRAMACAO = (
    AttributeError, IndexError, KeyError, NameError, TypeError, json.JSONDecodeError, OSError, UnicodeDecodeError,
)
_MOTIVOS_NA_LINHA = tuple(motivo.split("<", 1)[0] for motivo in MOTIVOS_FALHA)

PAGINAS_DE_ERRO = [
    pytest.param(tribunal, endpoint, padrao, id=f"{tribunal}.{endpoint}:{padrao}")
    for (tribunal, endpoint), leitura in LEITURAS.items()
    for padrao, motivo in leitura.ignorar.items()
    if motivo.endswith(PARSER_LEVANTA)
]


def _falha_alto(parser: Callable[..., Any], entrada: tuple) -> str | None:
    """``None`` se ``parser`` levanta de propósito ou marca a linha como falha, com aviso; senão, o que fez."""
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        try:
            resultado = parser(*entrada)
        except _ERROS_DE_PROGRAMACAO as erro:
            return f"levantou {type(erro).__name__} ({erro}), erro do código e não a recusa da página"
        except Exception:  # noqa: BLE001 - qualquer erro deliberado serve
            return None
    if any(motivo in str(aviso.message) for aviso in avisos for motivo in _MOTIVOS_NA_LINHA):
        return None  # endpoint com uma linha por processo: a falha fica na linha, com aviso
    return f"devolveu {type(resultado).__name__} sem erro nem aviso de falha"


@pytest.mark.parametrize(("tribunal", "endpoint", "padrao"), PAGINAS_DE_ERRO)
def test_pagina_de_erro_levanta_no_parser(tribunal, endpoint, padrao):
    """A página de recusa, bloqueio ou erro não vira busca vazia no parser público.

    O download do raspador já a reconhece; o parser, chamado sozinho sobre o
    que se salvou, tem de levantar também (docs/_dev/recusa-e-sessao.md > Recusa e bloqueio
    do portal).
    """
    leitura = LEITURAS[(tribunal, endpoint)]
    parser = _parser(tribunal, endpoint, leitura)
    arquivos = sorted(_pasta(tribunal, endpoint, leitura).glob(padrao))
    assert arquivos, f"{tribunal}.{endpoint}: {padrao!r} não casa com nenhum sample"
    falhas = [
        f"{arquivo.name}: {problema}"
        for arquivo in arquivos
        if (problema := _falha_alto(parser, leitura.entrada(arquivo)))
    ]
    assert not falhas, (
        f"{tribunal}.{endpoint}: o parser não levanta sobre a página de erro:\n * " + "\n * ".join(falhas)
        + "\nReconheça a página no parser com a marca que o download usa e levante o mesmo erro."
    )


def test_motivo_de_pagina_de_erro_diz_quem_levanta():
    """Página de erro em ``Leitura.ignorar`` ou o parser levanta, ou não chega a ele.

    "que o download levanta" sozinho é o motivo que deixava o parser ler a
    recusa como busca vazia; "levanta/recusa de propósito" sem o texto exato
    de :data:`PARSER_LEVANTA` escaparia de ``test_pagina_de_erro_levanta_no_parser``.
    """
    errados = [
        f"{tribunal}.{endpoint} {padrao!r}: {motivo!r}"
        for (tribunal, endpoint), leitura in LEITURAS.items()
        for padrao, motivo in leitura.ignorar.items()
        if re.search(r"\b(levanta|recusa)\b", motivo)
        and not (motivo.endswith(PARSER_LEVANTA) or "não chega ao parser" in motivo)
    ]
    assert not errados, (
        "Motivo de página de erro fora da regra; use PARSER_LEVANTA (e faça o parser levantar) "
        "ou diga por que a página não chega ao parser:\n * " + "\n * ".join(errados)
    )
