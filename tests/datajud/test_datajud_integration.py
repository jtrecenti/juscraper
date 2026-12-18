"""Integração do ``listar_processos`` e do ``contar_processos`` contra a API pública do DataJud.

No índice pequeno do TJRR: a primeira página (10 processos) dos ajuizados em
2020, a contagem do mesmo filtro, a mesma página filtrada por um órgão julgador
dela, a busca pelo número do primeiro processo, com o índice inferido do CNJ, e
três páginas coletadas com ``retomada``, interrompidas na segunda e retomadas
(nove requisições). Rodar com
``uv run pytest tests/datajud -m integration``.

O cluster do DataJud recusa buscas quando a fila enche (HTTP 429 com
``es_rejected_execution_exception``, timeout ou shards rejeitados), às vezes por
mais de 40 minutos. O teste falha nesse caso, sem ``xfail``: falha externa
aparece como falha, e a execução completa do workflow ``Integração`` a registra
na issue ``tribunal-quebrado`` (ver ``docs/_dev/integracao.md`` > **Estado-alvo da integração e
definição de pronto**).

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
from juscraper.core.exceptions import ColetaParcialError

pytestmark = pytest.mark.integration

FILTRO = {"tribunal": "TJRR", "ano_ajuizamento": 2020}


@pytest.fixture(scope="module")
def scraper() -> DatajudScraper:
    return jus.scraper("datajud", api_key=os.environ.get("JUSCRAPER_DATAJUD_API_KEY"))


@pytest.fixture(scope="module")
def processos(scraper: DatajudScraper) -> pd.DataFrame:
    """Primeira página, de 10 processos, dos ajuizados em 2020 no TJRR."""
    return scraper.listar_processos(paginas=1, tamanho_pagina=10, **FILTRO)


def test_primeira_pagina_com_as_colunas_esperadas(processos: pd.DataFrame):
    assert {"numeroProcesso", "classe", "tribunal"} <= set(processos.columns)
    assert len(processos) == 10
    assert (processos["tribunal"] == "TJRR").all()
    # O ajuizamento vem em ISO (``2020-...``) ou compacto (``2020...``).
    assert processos["dataAjuizamento"].astype(str).str.startswith("2020").all()


def test_contagem_do_mesmo_filtro(scraper: DatajudScraper):
    contagem = scraper.contar_processos(**FILTRO)

    assert contagem["tribunal"].tolist() == ["TJRR"]
    assert contagem["error"].isna().all()
    assert contagem["relation"].iloc[0] == "eq"
    assert contagem["count"].iloc[0] >= 10


def test_filtro_orgao_julgador_traz_so_o_orgao(scraper: DatajudScraper, processos: pd.DataFrame):
    """O nome do órgão vai como expressão: com ``match``, qualquer palavra do nome casava (17/12/2026)."""
    nome = next(o["nome"] for o in processos["orgaoJulgador"] if len(o["nome"].split()) >= 3)
    df = scraper.listar_processos(paginas=1, tamanho_pagina=10, orgao_julgador=nome, **FILTRO)
    assert len(df) > 0
    assert all(nome.lower() in o["nome"].lower() for o in df["orgaoJulgador"])


def test_busca_pelo_numero_infere_o_indice(scraper: DatajudScraper, processos: pd.DataFrame):
    numero = processos["numeroProcesso"].iloc[0]

    df = scraper.listar_processos(numero_processo=numero, paginas=1)

    assert numero in df["numeroProcesso"].tolist()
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
