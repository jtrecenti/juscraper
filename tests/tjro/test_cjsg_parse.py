"""Linhas inteiras do ``cjsg_parse`` do TJRO contra os samples reais.

Cada coluna é comparada com o valor literal do sample: trocar a chave do
``_source`` lida, o nome da coluna, a conversão de data ou a máscara CNJ
muda a linha.

``inteiro_teor_completo.json`` traz a ementa, o acórdão e o voto de um
processo, com o texto sem cortes; nos demais, a captura corta
``ds_modelo_documento`` em 500 caracteres.
"""
import copy
import json
from datetime import date
from typing import Any

import pandas as pd
import pytest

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
        "processo", "tipo", "tipo_decisao", "classe", "orgao_julgador", "orgao_julgador_colegiado", "instancia",
        "relator", "assunto",
        "data_julgamento", "data_publicacao", "ementa", "inteiro_teor", "grau_jurisdicao", "sistema_origem",
        "id_processo", "id_processo_documento", "id_documento_principal", "id_documento",
    ]
    assert _linha(df, 0) == {
        "processo": "0801036-50.2025.8.22.9000",
        "tipo": "EMENTA",
        "tipo_decisao": "ementa",
        "classe": "MANDADO DE SEGURANÇA CÍVEL",
        "orgao_julgador": "2ª Turma Recursal - Gabinete 01",
        "orgao_julgador_colegiado": "2ª Turma Recursal",
        "instancia": "turma_recursal",
        "relator": "ENIO SALVADOR VAZ",
        "assunto": "Turismo",
        "data_julgamento": date(2025, 12, 13),
        "ementa": "EMENTA\nTURMA RECURSAL. MANDADO DE SEGURANÇA. DIREITO PROCESSUAL CIVIL. DESCABIMENTO...",
        "inteiro_teor": None,
        "grau_jurisdicao": 2,
        "sistema_origem": "PJESG",
        "id_processo": 503206,
        "id_processo_documento": 30437734,
        "id_documento_principal": 30437780,
        "id_documento": "30437734-PJESG",
    }


def test_linha_da_camara_civel_na_segunda_pagina_lida():
    """O segundo hit de ``results_normal_page_01.json``, lido depois das 10 linhas de ``single_page.json``."""
    df = jus.scraper("tjro").cjsg_parse([_pagina("single_page.json"), _pagina("results_normal_page_01.json")])

    assert len(df) == 20
    assert _linha(df, 11) == {
        "processo": "7003840-67.2024.8.22.0001",
        "tipo": "EMENTA",
        "tipo_decisao": "ementa",
        "classe": "APELAÇÃO CÍVEL",
        "orgao_julgador": "Gabinete Des. Torres Ferreira",
        "orgao_julgador_colegiado": "2ª Câmara Cível",
        "instancia": "segundo_grau",
        "relator": "JOSE TORRES FERREIRA",
        "assunto": "Perdas e Danos",
        "data_julgamento": date(2025, 3, 27),
        "ementa": (
            "EMENTA\nDIREITO DO CONSUMIDOR. RECURSO DE APELAÇÃO. RESCISÃO CONTRATUAL. CANCELAMENTO UNILATERAL DE "
            "PASSAGENS AÉREAS. DANO MORAL. NÃO CONFIGURAÇÃO. RECURSO DESPROVIDO."
        ),
        "inteiro_teor": None,
        "grau_jurisdicao": 2,
        "sistema_origem": "PJESG",
        "id_processo": 437856,
        "id_processo_documento": 27477641,
        "id_documento_principal": 27477593,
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

    ``acordaos_sistema_antigo.json`` traz acórdãos de 2017 dos dois sistemas. O
    ``inteiro_teor`` fica fora: o sample guarda só os 500 primeiros caracteres do
    HTML, que no sistema antigo são o cabeçalho da página.
    """
    df = jus.scraper("tjro").cjsg_parse([_pagina("acordaos_sistema_antigo.json")])

    antigo = {str(coluna): valor for coluna, valor in df.iloc[0].items()}
    del antigo["inteiro_teor"]
    assert antigo == {
        "processo": "0005711-88.2014.8.22.0007",
        "tipo": "ACÓRDÃO",
        "tipo_decisao": "acordao",
        "classe": "APELAÇÃO",
        "orgao_julgador": "",
        "orgao_julgador_colegiado": "2ª Câmara Cível",
        "instancia": "segundo_grau",
        "relator": "MARCOS ALAOR DINIZ GRANGEIA",
        "assunto": "",
        "data_julgamento": date(2017, 12, 14),
        "data_publicacao": date(2017, 12, 18),
        "ementa": None,
        "grau_jurisdicao": 2,
        "sistema_origem": "SDSG_ACORDAO",
        "id_processo": 82158,
        "id_processo_documento": 884686,
        "id_documento_principal": pd.NA,
        "id_documento": "884686-SDSG_ACORDAO",
    }
    assert df.loc[df["sistema_origem"] == "PJESG", "id_documento"].tolist() == ["2966931-PJESG", "2035685-PJESG"]
    assert df.loc[df["sistema_origem"] == "PJESG", "data_publicacao"].isna().all()
    assert df.loc[df["sistema_origem"] == "SDSG_ACORDAO", "data_publicacao"].notna().all()


def _inteiro_teor_completo() -> pd.DataFrame:
    """As três linhas de ``inteiro_teor_completo.json``: o acórdão, o voto e a ementa."""
    return jus.scraper("tjro").cjsg_parse([_pagina("inteiro_teor_completo.json")])


@pytest.mark.parametrize(("tipo", "coluna", "comeco", "fim"), [
    (
        "ACÓRDÃO",
        "inteiro_teor",
        "PODER JUDICIÁRIO DO ESTADO DE RONDÔNIA\nTribunal de Justiça de Rondônia\nGabinete Des. Torres Ferreira\n",
        "\nPorto Velho, 09 de novembro de 2026\nJuiz Convocado HARUO MIZUSAKI\nRelator\nRodapé",
    ),
    (
        "VOTO",
        "inteiro_teor",
        "2. MÉRITO\nSuperada a preliminar, passo ao exame das questões de mérito",
        "mantidos os demais termos da sentença.\nÉ como voto.",
    ),
    (
        "EMENTA",
        "ementa",
        "Ementa: DIREITO DO CONSUMIDOR E PROCESSUAL CIVIL. APELAÇÃO CÍVEL.",
        "nº 7006609-79.2023.8.22.0002, Rel. Des. Torres Ferreira, j. 20.05.2024.",
    ),
], ids=["acordao", "voto", "ementa"])
def test_texto_sai_inteiro_em_ementa_ou_em_inteiro_teor(tipo, coluna, comeco, fim):
    """A ementa sai em ``ementa``; os outros tipos, inteiros, em ``inteiro_teor`` (#1330). A outra coluna fica vazia."""
    linha = _inteiro_teor_completo().set_index("tipo").loc[tipo]
    outra = "ementa" if coluna == "inteiro_teor" else "inteiro_teor"

    assert linha[outra] is None
    assert linha[coluna].startswith(comeco)
    assert linha[coluna].endswith(fim)
    assert "<" not in linha[coluna]


def test_acordao_traz_relatorio_voto_ementa_e_dispositivo():
    """O acórdão é o documento inteiro: relatório, voto, ementa e o dispositivo, nessa ordem."""
    texto = str(_inteiro_teor_completo().set_index("tipo").loc["ACÓRDÃO", "inteiro_teor"])

    partes = ["\nRELATÓRIO\n", "\nÉ o relatório.\nVOTO\n", "\nÉ como voto.\nEmenta: ", "\nACÓRDÃO\nVistos"]
    posicoes = [texto.find(parte) for parte in partes]
    assert -1 not in posicoes
    assert posicoes == sorted(posicoes)


def test_ementa_e_voto_se_ligam_ao_acordao_pelo_id_documento_principal():
    """O ``id_documento_principal`` da ementa e do voto é o ``id_processo_documento`` do acórdão, no mesmo sistema."""
    df = _inteiro_teor_completo()
    acordaos = df[df["tipo"] == "ACÓRDÃO"]
    outros = df[df["tipo"] != "ACÓRDÃO"]

    juntos = outros.merge(
        acordaos,
        left_on=["sistema_origem", "id_documento_principal"],
        right_on=["sistema_origem", "id_processo_documento"],
        suffixes=("", "_acordao"),
    )

    assert sorted(juntos["tipo"]) == ["EMENTA", "VOTO"]
    assert (juntos["id_documento_acordao"] == "37206970-PJESG").all()
    assert df["id_processo"].tolist() == [551446] * 3
    assert df[["id_processo", "id_processo_documento", "id_documento_principal"]].dtypes.eq("Int64").all()
    assert acordaos["id_documento_principal"].isna().all()


def test_id_que_nao_e_numero_sai_vazio_sem_derrubar_a_pagina():
    """Id vazio no voto sai ``<NA>``, o id em texto vira número, e o resto da página não muda."""
    pagina = _pagina("inteiro_teor_completo.json")
    alterada = copy.deepcopy(pagina)
    voto, ementa = alterada["hits"]["hits"][1:]
    assert (voto["_source"]["tipo"], ementa["_source"]["tipo"]) == ("VOTO", "EMENTA")
    voto["_source"]["id_documento_principal"] = ""
    ementa["_source"]["id_processo"] = "551446"
    tjro = jus.scraper("tjro")

    df = tjro.cjsg_parse([alterada])

    esperado = tjro.cjsg_parse([pagina])
    esperado.loc[1, "id_documento_principal"] = pd.NA
    pd.testing.assert_frame_equal(df, esperado)
