"""Linhas inteiras do ``cjsg_parse`` do TJRO contra os samples reais.

Cada coluna é comparada com o valor literal do sample: trocar a chave do
``_source`` lida, o nome da coluna, a conversão de data ou a máscara CNJ
muda a linha.
"""
import copy
import json
from datetime import date
from typing import Any

import pandas as pd

import juscraper as jus
from tests._helpers import load_sample


def _pagina(sample: str) -> dict[str, Any]:
    pagina: dict[str, Any] = json.loads(load_sample("tjro", f"cjsg/{sample}"))
    return pagina


def _linha(df: pd.DataFrame, i: int) -> dict[str, Any]:
    """A linha ``i`` como dicionário, sem ``data_publicacao``, que os documentos do PJe trazem vazia (``NaT``)."""
    linha = {str(coluna): valor for coluna, valor in df.iloc[i].items()}
    # ``dtpublicacao`` é ``null`` em todo documento do PJe; a coluna sai convertida em data, vazia.
    assert linha.pop("data_publicacao") is pd.NaT
    return linha


def test_linha_da_turma_recursal():
    """O primeiro hit de ``single_page.json``, com a ementa tirada do HTML e o número com a máscara CNJ."""
    df = jus.scraper("tjro").cjsg_parse([_pagina("single_page.json")])

    assert list(df.columns) == [
        "processo", "tipo", "classe", "orgao_julgador", "orgao_julgador_colegiado", "relator", "assunto",
        "data_julgamento", "data_publicacao", "ementa", "grau_jurisdicao", "sistema_origem", "id_documento",
    ]
    assert _linha(df, 0) == {
        "processo": "0801036-50.2025.8.22.9000",
        "tipo": "EMENTA",
        "classe": "MANDADO DE SEGURANÇA CÍVEL",
        "orgao_julgador": "2ª Turma Recursal - Gabinete 01",
        "orgao_julgador_colegiado": "2ª Turma Recursal",
        "relator": "ENIO SALVADOR VAZ",
        "assunto": "Turismo",
        "data_julgamento": date(2025, 12, 13),
        "ementa": "EMENTA\nTURMA RECURSAL. MANDADO DE SEGURANÇA. DIREITO PROCESSUAL CIVIL. DESCABIMENTO...",
        "grau_jurisdicao": 2,
        "sistema_origem": "PJESG",
        "id_documento": "30437734-PJESG",
    }


def test_linha_da_camara_civel_na_segunda_pagina_lida():
    """O segundo hit de ``results_normal_page_01.json``, lido depois das 10 linhas de ``single_page.json``."""
    df = jus.scraper("tjro").cjsg_parse([_pagina("single_page.json"), _pagina("results_normal_page_01.json")])

    assert len(df) == 20
    assert _linha(df, 11) == {
        "processo": "7003840-67.2024.8.22.0001",
        "tipo": "EMENTA",
        "classe": "APELAÇÃO CÍVEL",
        "orgao_julgador": "Gabinete Des. Torres Ferreira",
        "orgao_julgador_colegiado": "2ª Câmara Cível",
        "relator": "JOSE TORRES FERREIRA",
        "assunto": "Perdas e Danos",
        "data_julgamento": date(2025, 3, 27),
        "ementa": (
            "EMENTA\nDIREITO DO CONSUMIDOR. RECURSO DE APELAÇÃO. RESCISÃO CONTRATUAL. CANCELAMENTO UNILATERAL DE "
            "PASSAGENS AÉREAS. DANO MORAL. NÃO CONFIGURAÇÃO. RECURSO DESPROVIDO."
        ),
        "grau_jurisdicao": 2,
        "sistema_origem": "PJESG",
        "id_documento": "27477641-PJESG",
    }


def test_hit_sem_numero_de_processo_fica_com_o_processo_vazio():
    """O hit sem ``nr_processo`` sai com ``processo`` vazio, sem derrubar a página (refs #194, #201).

    É o primeiro hit real de ``single_page.json`` sem a chave; as demais colunas não mudam.
    """
    pagina = _pagina("single_page.json")
    sem_numero = copy.deepcopy(pagina)
    del sem_numero["hits"]["hits"][0]["_source"]["nr_processo"]
    tjro = jus.scraper("tjro")

    df = tjro.cjsg_parse([sem_numero])

    assert df["processo"].tolist()[0] is None
    pd.testing.assert_frame_equal(df.drop(columns="processo"), tjro.cjsg_parse([pagina]).drop(columns="processo"))


def test_data_de_publicacao_so_no_acordao_do_sistema_antigo():
    """O portal preenche ``dtpublicacao`` só nos documentos do sistema antigo (``SDSG_*``), não nos do PJe.

    ``acordaos_sistema_antigo.json`` traz acórdãos de 2017 dos dois sistemas. A
    ``ementa`` fica fora: o sample guarda só os 500 primeiros caracteres do HTML,
    que no sistema antigo são o cabeçalho da página.
    """
    df = jus.scraper("tjro").cjsg_parse([_pagina("acordaos_sistema_antigo.json")])

    antigo = {str(coluna): valor for coluna, valor in df.iloc[0].items()}
    del antigo["ementa"]
    assert antigo == {
        "processo": "0005711-88.2014.8.22.0007",
        "tipo": "ACÓRDÃO",
        "classe": "APELAÇÃO",
        "orgao_julgador": "",
        "orgao_julgador_colegiado": "2ª Câmara Cível",
        "relator": "MARCOS ALAOR DINIZ GRANGEIA",
        "assunto": "",
        "data_julgamento": date(2017, 12, 14),
        "data_publicacao": date(2017, 12, 18),
        "grau_jurisdicao": 2,
        "sistema_origem": "SDSG_ACORDAO",
        "id_documento": "884686-SDSG_ACORDAO",
    }
    assert df.loc[df["sistema_origem"] == "PJESG", "id_documento"].tolist() == ["2966931-PJESG", "2035685-PJESG"]
    assert df.loc[df["sistema_origem"] == "PJESG", "data_publicacao"].isna().all()
    assert df.loc[df["sistema_origem"] == "SDSG_ACORDAO", "data_publicacao"].notna().all()
