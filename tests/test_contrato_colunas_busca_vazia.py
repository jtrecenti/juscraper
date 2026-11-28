"""A busca sem resultados traz as mesmas colunas da busca com resultados.

Antes, o DataFrame vazio vinha sem nenhuma coluna, e ``df["processo"]``
levantava ``KeyError`` (#641). O contrato roda sobre as respostas reais
gravadas, lidas como em :mod:`tests.schemas.test_output_columns`
(:data:`~tests.schemas.test_output_columns.LEITURAS`): todo sample que o
parser lê sem nenhuma linha é uma busca vazia, e os demais são a referência.
Endpoint ou sample novo entra sozinho.

* Parser de colunas próprias: a busca vazia traz, na mesma ordem, as colunas
  de algum sample com resultados. Cada tribunal mantém as colunas que o
  parser dele entrega; nenhuma coluna herdada do schema é imposta.
* Parser que repassa o JSON do backend
  (:data:`~tests.schemas.test_output_columns.SO_NOMES_DEPRECADOS`): sem linha,
  não há de onde ler as chaves do backend, e a busca vazia traz as colunas
  canônicas que o parser garante, declaradas no ``Output*`` e entregues
  pelos samples com resultados.

Endpoint lido sem sample vazio vai em :data:`SEM_BUSCA_VAZIA`, com o motivo.
"""
import json
import warnings
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.aggregators.comunica_cnj.client import _comunicacoes
from juscraper.core.exceptions import RetryExhaustedError
from juscraper.courts.stf.parse import parse_decisoes, tabela_decisoes
from juscraper.courts.tjdft.parse import cjsg_tabela as tabela_tjdft
from juscraper.courts.tjmt.parse import cjsg_tabela as tabela_tjmt
from tests.schemas._registro import OUTPUT_SCHEMAS, resolve
from tests.schemas.test_output_columns import LEITURAS, SO_NOMES_DEPRECADOS, _arquivos, _paginas


def _decisoes_stf(resposta: dict[str, Any]) -> pd.DataFrame:
    return tabela_decisoes(parse_decisoes([resposta]))


def _decisoes_falcao(dados: dict[str, Any], colecao: str) -> pd.DataFrame:
    """Pelo ``listar_decisoes_parse``, que lê a pasta gravada pelo download."""
    with TemporaryDirectory() as pasta:
        Path(pasta, f"{colecao}_1.json").write_text(json.dumps(dados), encoding="utf-8")
        tabela: pd.DataFrame = jus.scraper("falcao").listar_decisoes_parse(pasta)
    return tabela


#: Endpoints cujo parser de LEITURAS devolve linhas (lista de dicts): aqui vale
#: o DataFrame que o método público monta a partir delas.
TABELAS = {
    ("tjmt", "cjsg"): tabela_tjmt,
    ("tjdft", "cjsg"): tabela_tjdft,
    ("stf", "listar_decisoes"): _decisoes_stf,
    ("comunica_cnj", "listar_comunicacoes"): lambda resposta: _comunicacoes([resposta]),
    ("falcao", "listar_decisoes"): _decisoes_falcao,
}

_DETALHE = "detalhe de processo pedido pelo número, não busca: não há resposta sem resultado"
_PDPJ_DETALHE = (
    "tabela do detalhe de um processo do PDPJ, não busca; o processo sem item está em "
    "tests/pdpj/test_pdpj_resultado_vazio.py"
)

#: Endpoints de LEITURAS sem sample lido sem linhas. Motivo obrigatório.
SEM_BUSCA_VAZIA: dict[tuple[str, str], str] = {
    ("tjsp", "cpopg"): _DETALHE,
    ("tjsp", "cposg"): _DETALHE,
    ("tjmg", "cposg"): _DETALHE,
    ("trf1", "cpopg"): _DETALHE,
    ("trf5", "cpopg"): _DETALHE,
    ("tjpe", "cpopg"): _DETALHE,
    ("trf6", "cpopg"): _DETALHE,
    ("jusbr", "cpopg"): _DETALHE,
    ("pdpj", "cpopg"): _DETALHE,
    ("pdpj", "documentos"): _PDPJ_DETALHE,
    ("pdpj", "movimentos"): _PDPJ_DETALHE,
    ("pdpj", "partes"): _PDPJ_DETALHE,
    ("stf", "contar_decisoes"): "contagem por faceta: a busca vazia traz a linha do total, com zero",
    ("pdpj", "pesquisa"): (
        "a captura do PDPJ pede login do Jus.br, sem sample de busca vazia; a pesquisa sem "
        "resultado está em tests/pdpj/test_pdpj_resultado_vazio.py"
    ),
}


def _montar(tribunal: str, endpoint: str) -> Any:
    """A função que monta o DataFrame do endpoint a partir da entrada da leitura."""
    leitura = LEITURAS[(tribunal, endpoint)]
    return (
        TABELAS.get((tribunal, endpoint))
        or leitura.parser
        or getattr(jus.scraper(tribunal), f"{endpoint}_parse")
    )


@cache
def _tabelas(tribunal: str, endpoint: str) -> dict[str, pd.DataFrame]:
    """Arquivo de sample -> DataFrame que o endpoint entrega a partir dele."""
    leitura = LEITURAS[(tribunal, endpoint)]
    montar = _montar(tribunal, endpoint)
    tabelas = {}
    for arquivo in _arquivos(tribunal, endpoint, leitura):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tabela = montar(*leitura.entrada(arquivo))
        if not isinstance(tabela, pd.DataFrame):
            pytest.fail(
                f"{tribunal}.{endpoint}: o parser devolve {type(tabela).__name__}; "
                "mapeie em TABELAS a função que monta o DataFrame do método público"
            )
        tabelas[arquivo.name] = tabela
    return tabelas


CASOS = [
    pytest.param(tribunal, endpoint, id=f"{tribunal}.{endpoint}")
    for tribunal, endpoint in LEITURAS
    if (tribunal, endpoint) not in SEM_BUSCA_VAZIA
]


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_busca_vazia_traz_as_colunas_da_busca_com_resultados(tribunal, endpoint):
    tabelas = _tabelas(tribunal, endpoint)
    vazias = {nome: tabela for nome, tabela in tabelas.items() if tabela.empty}
    cheias = [list(tabela.columns) for tabela in tabelas.values() if not tabela.empty]
    assert vazias, (
        f"{tribunal}.{endpoint}: nenhum sample sem resultados. Grave a busca vazia pelo "
        "script de tests/fixtures/capture/ ou registre o motivo em SEM_BUSCA_VAZIA."
    )
    assert cheias, f"{tribunal}.{endpoint}: nenhum sample com resultados para comparar"

    if (tribunal, endpoint) in SO_NOMES_DEPRECADOS:
        declaradas = set(resolve(*OUTPUT_SCHEMAS[(tribunal, endpoint)]).model_fields)
        canonicas = declaradas & set().union(*cheias)
        for nome, vazia in vazias.items():
            colunas = list(vazia.columns)
            assert colunas, f"{tribunal}.{endpoint}: {nome} sai sem nenhuma coluna"
            assert set(colunas) <= canonicas, (
                f"{tribunal}.{endpoint}: {nome} traz colunas fora das canônicas entregues "
                f"com resultados: {sorted(set(colunas) - canonicas)}"
            )
        return

    for nome, vazia in vazias.items():
        assert list(vazia.columns) in cheias, (
            f"{tribunal}.{endpoint}: {nome} sai com {list(vazia.columns)}, que não são as "
            f"colunas de nenhum sample com resultados ({cheias[0]}, ...)"
        )


@pytest.mark.parametrize(
    ("tribunal", "endpoint"),
    [caso for caso in CASOS if LEITURAS[tuple(caso.values)].entrada is _paginas],
)
def test_lista_sem_paginas_traz_as_colunas_da_pagina_vazia(tribunal, endpoint):
    """``<endpoint>_parse([])``, sem nenhuma página, sai como a página sem resultados."""
    vazias = [tabela for tabela in _tabelas(tribunal, endpoint).values() if tabela.empty]
    assert vazias, f"{tribunal}.{endpoint}: nenhum sample sem resultados"
    assert list(pd.DataFrame(_montar(tribunal, endpoint)([])).columns) == list(vazias[0].columns)


def test_sem_busca_vazia_sem_orfaos():
    assert set(SEM_BUSCA_VAZIA) <= set(LEITURAS), sorted(set(SEM_BUSCA_VAZIA) - set(LEITURAS))


@responses.activate
def test_bloqueio_nao_vira_busca_vazia_no_json(mocker):
    """O 403 do portal levanta erro em vez de virar DataFrame vazio com as colunas.

    No HTML do TJGO, a página do Turnstile vira vazio com aviso: ver
    ``tests/tjgo/test_cjsg_contract.py::test_cjsg_busca_vazia_avisa_do_turnstile``.
    """
    mocker.patch("time.sleep")
    responses.add(responses.POST, "https://jurisprudencia.tjrn.jus.br/api/pesquisar", status=403)

    with pytest.raises(RetryExhaustedError):
        jus.scraper("tjrn").cjsg("dano moral", paginas=1)
