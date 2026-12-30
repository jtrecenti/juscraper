"""A busca sem resultados traz as mesmas colunas da busca com resultados.

Antes, o DataFrame vazio vinha sem nenhuma coluna, e ``df["processo"]``
levantava ``KeyError`` (#641). O contrato roda sobre as respostas reais
gravadas, lidas como em :mod:`tests.schemas._output_columns`
(:data:`~tests.schemas._output_columns.LEITURAS`): todo sample que o
parser lê sem nenhuma linha é uma busca vazia, e os demais são a referência.
Endpoint ou sample novo entra sozinho.

* Parser de colunas próprias: a busca vazia traz, na mesma ordem, as colunas
  de algum sample com resultados. Cada tribunal mantém as colunas que o
  parser dele entrega; nenhuma coluna herdada do schema é imposta.
* Parser que repassa o JSON do backend
  (:data:`~tests.schemas._output_columns.SO_NOMES_DEPRECADOS`): sem linha,
  não há de onde ler as chaves do backend, e a busca vazia traz as colunas
  canônicas que o parser garante, declaradas no ``Output*`` e entregues
  pelos samples com resultados.

Endpoint lido sem sample vazio vai em :data:`SEM_BUSCA_VAZIA`, com o motivo.
"""
import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import RetryExhaustedError
from tests._tooling import exigir_sem_sobra
from tests.schemas._output_columns import LEITURAS, SO_NOMES_DEPRECADOS, _paginas, resultados_lidos
from tests.schemas._registro import OUTPUT_SCHEMAS, resolve

_DETALHE = "detalhe de processo pedido pelo número, não busca: não há resposta sem resultado"
_PDPJ_DETALHE = (
    "tabela do detalhe de um processo do PDPJ, não busca; o processo sem item está em "
    "tests/pdpj/test_pdpj_resultado_vazio.py"
)

#: Endpoints de LEITURAS sem sample lido sem linhas. Motivo obrigatório.
SEM_BUSCA_VAZIA: dict[tuple[str, str], str] = {
    ("tjsp", "cpopg"): _DETALHE,
    **dict.fromkeys(
        [("tjac", "cpopg"), ("tjal", "cpopg"), ("tjam", "cpopg"), ("tjce", "cpopg"), ("tjms", "cpopg")], _DETALHE
    ),
    **dict.fromkeys(
        [(sigla, "cposg") for sigla in ("tjsp", "tjac", "tjal", "tjam", "tjce", "tjms")], _DETALHE
    ),
    ("tjmg", "cposg"): _DETALHE,
    ("trf5", "cpopg"): _DETALHE,
    ("tjpe", "cpopg"): _DETALHE,
    ("trf6", "cpopg"): _DETALHE,
    **dict.fromkeys([("trf1", "cpopg"), ("trf1", "cposg"), ("trf3", "cpopg"), ("trf3", "cposg")], _DETALHE),
    **dict.fromkeys(
        [("cnj", "listar_justica_em_numeros"), ("cnj", "listar_indicadores")],
        "a base inteira num arquivo: não há resposta sem resultado, e o filtro fora dela levanta",
    ),
    ("cnj", "detalhar_atos"): "pedido por id de ato, não busca: o que falha sai numa linha com motivo_falha",
    ("jusbr", "cpopg"): _DETALHE,
    ("pdpj", "cpopg"): _DETALHE,
    ("pdpj", "documentos"): _PDPJ_DETALHE,
    ("pdpj", "movimentos"): _PDPJ_DETALHE,
    ("pdpj", "partes"): _PDPJ_DETALHE,
    ("stm", "baixar_modais"): (
        "um modal por sample, pedido pelo id do acórdão, não busca; a entrada sem acórdão está em "
        "tests/stm/test_modais_contract.py"
    ),
    ("stm", "movimentacoes"): (
        "pedido por id de processo, não busca: a resposta vazia sai numa linha com vazio=True e as mesmas "
        "colunas (samples/movimentacoes/vazio.html)"
    ),
    **dict.fromkeys([("stf", "listar_pecas"), ("stf", "baixar_pecas")], (
        "pedido por processo ou por peça, não busca: o que falha sai numa linha com motivo_falha "
        "(tests/stf/test_pecas_contract.py)"
    )),
    **dict.fromkeys([("stf", "listar_estatisticas"), ("stf", "listar_informativos")], (
        "arquivo inteiro que o STF publica, não busca; o que vem sem linhas levanta "
        "(tests/stf/test_publicacoes_contract.py)"
    )),
    ("stf", "consultar_processos"): (
        "pedido por processo, não busca: o que falha sai numa linha com motivo_falha "
        "(tests/stf/test_processos_contract.py)"
    ),
    **dict.fromkeys([("stf", "listar_audiencias"), ("stf", "baixar_documentos_audiencias")], (
        "a lista inteira, sem filtro: a página sem audiência levanta (tests/stf/test_audiencias_contract.py)"
    )),
    ("falcao", "contar_por_tribunal"): "contagem por tribunal: a busca vazia traz todos, com zero",
    ("stf", "listar_facetas"): "contagem por faceta: a busca vazia traz a linha do total, com zero",
    ("pdpj", "pesquisa"): (
        "a captura do PDPJ pede login do Jus.br, sem sample de busca vazia; a pesquisa sem "
        "resultado está em tests/pdpj/test_pdpj_resultado_vazio.py"
    ),
}


def _parser(tribunal: str, endpoint: str):
    leitura = LEITURAS[(tribunal, endpoint)]
    return leitura.parser or getattr(jus.scraper(tribunal), f"{endpoint}_parse")


def _tabelas(tribunal: str, endpoint: str) -> dict[str, pd.DataFrame]:
    """Arquivo de sample -> DataFrame que o endpoint entrega a partir dele."""
    tabelas = resultados_lidos(tribunal, endpoint)
    listas = sorted(nome for nome, tabela in tabelas.items() if not isinstance(tabela, pd.DataFrame))
    assert not listas, (
        f"{tribunal}.{endpoint}: o parser de LEITURAS não devolve DataFrame em {listas[:3]}; "
        "aponte Leitura.parser para a função que monta o DataFrame do método público"
    )
    return tabelas


def _vazias(tribunal: str, endpoint: str) -> dict[str, pd.DataFrame]:
    return {nome: tabela for nome, tabela in _tabelas(tribunal, endpoint).items() if tabela.empty}


COM_BUSCA_VAZIA = [chave for chave in LEITURAS if chave not in SEM_BUSCA_VAZIA]


def _casos(chaves: list) -> list:
    return [pytest.param(*chave, id=".".join(chave)) for chave in chaves]


@pytest.mark.parametrize(("tribunal", "endpoint"), _casos(COM_BUSCA_VAZIA))
def test_busca_vazia_traz_as_colunas_da_busca_com_resultados(tribunal, endpoint):
    vazias = _vazias(tribunal, endpoint)
    cheias = [list(tabela.columns) for tabela in _tabelas(tribunal, endpoint).values() if not tabela.empty]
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
    ("tribunal", "endpoint"), _casos([chave for chave in COM_BUSCA_VAZIA if LEITURAS[chave].entrada is _paginas])
)
def test_lista_sem_paginas_traz_as_colunas_da_pagina_vazia(tribunal, endpoint):
    """``<endpoint>_parse([])``, sem nenhuma página, sai como uma página sem resultados.

    O endpoint com mais de uma base (o ``cjsg`` do TJMG) tem uma página vazia de cada formato.
    """
    vazias = [list(vazia.columns) for vazia in _vazias(tribunal, endpoint).values()]
    assert list(_parser(tribunal, endpoint)([]).columns) in vazias


def _sem_linhas(resultado: object) -> bool:
    """Tabela vazia, lista de registros vazia ou, no dict de tabelas (``cpopg`` do eSAJ), a tabela pivô vazia."""
    if isinstance(resultado, dict):
        resultado = resultado.get("basicos", resultado.get("processos", pd.DataFrame()))
    if isinstance(resultado, pd.DataFrame):
        return resultado.empty
    return isinstance(resultado, list) and not resultado


def test_sem_busca_vazia_sem_orfaos():
    exigir_sem_sobra("SEM_BUSCA_VAZIA", SEM_BUSCA_VAZIA, LEITURAS)


@pytest.mark.parametrize(("tribunal", "endpoint"), _casos(sorted(set(SEM_BUSCA_VAZIA) & set(LEITURAS))))
def test_sem_busca_vazia_ainda_sem_sample_vazio(tribunal, endpoint):
    """O endpoint que ganhou sample sem linhas sai de :data:`SEM_BUSCA_VAZIA` e passa pela conferência das colunas."""
    vazios = [nome for nome, resultado in resultados_lidos(tribunal, endpoint).items() if _sem_linhas(resultado)]
    assert not vazios, f"SEM_BUSCA_VAZIA: {tribunal}.{endpoint} já tem sample sem linhas ({vazios}); tire a exceção."


@responses.activate
def test_bloqueio_nao_vira_busca_vazia_no_json(mocker):
    """O 403 do portal levanta erro em vez de virar DataFrame vazio com as colunas."""
    mocker.patch("time.sleep")
    responses.add(responses.POST, "https://jurisprudencia.tjrn.jus.br/api/pesquisar", status=403)

    with pytest.raises(RetryExhaustedError):
        jus.scraper("tjrn").cjsg("dano moral", paginas=1)
