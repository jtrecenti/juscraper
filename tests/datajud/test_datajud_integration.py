"""Integração do ``listar_processos`` e do ``contar_processos`` contra a API pública do DataJud.

No índice pequeno do TJRR: a primeira página (10 processos) dos ajuizados em
2020, a contagem do mesmo filtro, a busca pelo número do primeiro processo, com
o índice inferido do CNJ, e três páginas coletadas com ``retomada``,
interrompidas na segunda e retomadas. Cada filtro de seleção (``classe``,
``assunto``, ``movimentos_codigo``, ``tipos_movimentacao``, as datas de
ajuizamento e o ``orgao_julgador``) é contado com o ``contar_processos``, entre
zero e o total sem ele, e conferido na página 1 do ``listar_processos`` contra a
coluna; os valores são do índice do TJRR (sonda de 18/12/2026). São cerca de 25
requisições. Rodar com ``uv run pytest tests/datajud -m integration``.

O cluster do DataJud recusa buscas quando a fila enche (HTTP 429 com
``es_rejected_execution_exception``, timeout ou shards rejeitados), às vezes por
mais de 40 minutos. O teste falha nesse caso, sem ``xfail``: falha externa
aparece como falha, e a execução completa do workflow ``Integração`` a registra
na issue ``tribunal-quebrado``. Antes de tratar a falha como regressão, conferir o cluster com
``curl`` direto no ``_search`` do índice.

``JUSCRAPER_DATAJUD_API_KEY`` troca a chave padrão quando o CNJ a recusa (HTTP
401; a vigente fica em https://datajud-wiki.cnj.jus.br/api-publica/acesso).
"""
import os
from typing import Any
from unittest import mock

import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper.aggregators.datajud.client import DatajudScraper
from juscraper.aggregators.datajud.mappings import TIPOS_MOVIMENTACAO
from juscraper.core.exceptions import ColetaParcialError

pytestmark = pytest.mark.integration

FILTRO: dict[str, Any] = {"tribunal": "TJRR", "ano_ajuizamento": 2020}


@pytest.fixture(scope="module")
def scraper() -> DatajudScraper:
    return jus.scraper("datajud", api_key=os.environ.get("JUSCRAPER_DATAJUD_API_KEY"))


@pytest.fixture(scope="module")
def processos(scraper: DatajudScraper) -> pd.DataFrame:
    """Primeira página, de 10 processos, dos ajuizados em 2020 no TJRR."""
    return scraper.listar_processos(paginas=1, tamanho_pagina=10, tribunal="TJRR", ano_ajuizamento=2020)


@pytest.fixture(scope="module")
def total(scraper: DatajudScraper) -> int:
    """Processos ajuizados em 2020 no TJRR: o total sem os filtros dos testes."""
    contagem = scraper.contar_processos(tribunal="TJRR", ano_ajuizamento=2020)
    assert contagem["tribunal"].tolist() == ["TJRR"]
    return _contagem(contagem)


def _contagem(contagem: pd.DataFrame) -> int:
    assert contagem["error"].isna().all()
    assert contagem["relation"].iloc[0] == "eq"
    return int(contagem["count"].iloc[0])


def test_primeira_pagina_com_as_colunas_esperadas(processos: pd.DataFrame):
    assert {"numeroProcesso", "classe", "tribunal"} <= set(processos.columns)
    assert len(processos) == 10
    assert (processos["tribunal"] == "TJRR").all()
    # O ajuizamento vem em ISO (``2020-...``) ou compacto (``2020...``).
    assert processos["dataAjuizamento"].astype(str).str.startswith("2020").all()


def test_ano_ajuizamento_corta_o_indice_do_tribunal(scraper: DatajudScraper, total: int):
    """O ``tribunal`` escolhe o índice (coluna ``tribunal``), e o ano de ajuizamento corta o total dele."""
    contagem = scraper.contar_processos(tribunal="TJRR")

    assert contagem["tribunal"].tolist() == ["TJRR"]
    assert 10 <= total < _contagem(contagem)


def test_filtro_datas_de_ajuizamento(scraper: DatajudScraper, total: int):
    """Março de 2020: o total cai, e a página 1 só traz ajuizados no mês, em ISO ou no formato compacto."""
    n = _contagem(scraper.contar_processos(tribunal="TJRR", data_ajuizamento_inicio="2020-03-01",
                                           data_ajuizamento_fim="2020-03-31"))
    df = scraper.listar_processos(paginas=1, tamanho_pagina=10, tribunal="TJRR", data_ajuizamento_inicio="2020-03-01",
                                  data_ajuizamento_fim="2020-03-31")

    assert 0 < n < total
    assert len(df) > 0
    assert df["dataAjuizamento"].astype(str).str.replace("-", "").str.startswith("202003").all()


def test_filtro_classe(scraper: DatajudScraper, total: int):
    """Classe 198 (Apelação Cível): 2.184 dos 31.763 ajuizados em 2020 (18/12/2026)."""
    n = _contagem(scraper.contar_processos(classe="198", **FILTRO))
    df = scraper.listar_processos(paginas=1, tamanho_pagina=10, classe="198", **FILTRO)

    assert 0 < n < total
    assert len(df) > 0
    assert {c["codigo"] for c in df["classe"]} == {198}


def test_filtro_assunto(scraper: DatajudScraper, total: int):
    """Assunto 10433 (Indenização por Dano Moral): 2.334 dos 31.763 (18/12/2026)."""
    n = _contagem(scraper.contar_processos(assunto=["10433"], **FILTRO))
    df = scraper.listar_processos(paginas=1, tamanho_pagina=10, assunto=["10433"], **FILTRO)

    assert 0 < n < total
    assert len(df) > 0
    assert all(10433 in {a["codigo"] for a in assuntos} for assuntos in df["assuntos"])


def test_filtro_movimentos_codigo(scraper: DatajudScraper, total: int):
    """Movimento 246 (arquivamento definitivo); a página vem com os movimentos para a conferência."""
    n = _contagem(scraper.contar_processos(movimentos_codigo=[246], **FILTRO))
    df = scraper.listar_processos(paginas=1, tamanho_pagina=10, movimentos_codigo=[246], mostrar_movs=True, **FILTRO)

    assert 0 < n < total
    assert len(df) > 0
    assert all(246 in {m["codigo"] for m in movimentos} for movimentos in df["movimentos"])


def test_filtro_tipos_movimentacao(scraper: DatajudScraper, total: int):
    """A categoria ``sentenca`` vira os códigos de ``TIPOS_MOVIMENTACAO``; cada processo tem um deles."""
    codigos = set(TIPOS_MOVIMENTACAO["sentenca"])
    n = _contagem(scraper.contar_processos(tipos_movimentacao=["sentenca"], **FILTRO))
    df = scraper.listar_processos(
        paginas=1, tamanho_pagina=10, tipos_movimentacao=["sentenca"], mostrar_movs=True, **FILTRO
    )

    assert 0 < n < total
    assert len(df) > 0
    assert all(codigos & {m["codigo"] for m in movimentos} for movimentos in df["movimentos"])


def test_filtro_orgao_julgador_traz_so_o_orgao(scraper: DatajudScraper, processos: pd.DataFrame, total: int):
    """O nome do órgão vai como expressão: com ``match``, qualquer palavra do nome casava (17/12/2026)."""
    nome = next(o["nome"] for o in processos["orgaoJulgador"] if len(o["nome"].split()) >= 3)
    n = _contagem(scraper.contar_processos(orgao_julgador=nome, **FILTRO))
    df = scraper.listar_processos(paginas=1, tamanho_pagina=10, orgao_julgador=nome, **FILTRO)

    assert 0 < n < total
    assert len(df) > 0
    assert all(nome.lower() in o["nome"].lower() for o in df["orgaoJulgador"])


def test_busca_pelo_numero_infere_o_indice(scraper: DatajudScraper, processos: pd.DataFrame):
    numero = processos["numeroProcesso"].iloc[0]

    df = scraper.listar_processos(numero_processo=numero, paginas=1)

    assert numero in df["numeroProcesso"].tolist()
    assert _contagem(scraper.contar_processos(numero_processo=numero)) == 1
    assert (df["tribunal"] == "TJRR").all()


def test_retomada_interrompida_continua_do_cursor_e_da_a_coleta_sem_retomada(scraper: DatajudScraper, tmp_path):
    """Três páginas: a sessão cai na segunda, a seguinte pede só a segunda e a terceira."""
    sem_retomada = scraper.listar_processos(paginas=range(1, 4), tamanho_pagina=10, **FILTRO)

    buscar = vars(DatajudScraper)["_buscar"]

    def cai_na_segunda(self: DatajudScraper, alias: str, payload: dict[str, Any]) -> Any:
        if queda.call_count == 2:
            raise requests.ConnectionError("queda simulada na segunda página")
        return buscar(self, alias, payload)

    with (
        mock.patch.object(DatajudScraper, "_buscar", side_effect=cai_na_segunda, autospec=True) as queda,
        pytest.raises(ColetaParcialError) as erro,
    ):
        scraper.listar_processos(paginas=range(1, 4), tamanho_pagina=10, retomada=tmp_path, **FILTRO)
    assert len(erro.value.resultado) == 10

    with mock.patch.object(DatajudScraper, "_buscar", side_effect=buscar, autospec=True) as retomada:
        df = scraper.listar_processos(paginas=range(1, 4), tamanho_pagina=10, retomada=tmp_path, **FILTRO)

    assert retomada.call_count == 2  # a página 1 veio da pasta
    pd.testing.assert_frame_equal(df, sem_retomada)
