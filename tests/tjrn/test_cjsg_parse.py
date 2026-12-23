"""Testes offline do parser do ``cjsg`` do TJRN sobre samples reais.

O ``_source`` do Elasticsearch do TJRN nao tem ``relator`` nem
``tipo_decisao``: o parser le ``magistrado`` e ``tipo_teor``. Os samples
``decisoes_*`` trazem um tipo de decisao cada (acordao, monocratica e
sentenca); na sentenca, ``magistrado`` e o juiz de 1o grau.
"""
import json
from datetime import date

import pytest

from juscraper.courts.tjrn.parse import cjsg_parse_manager
from tests._helpers import load_sample


@pytest.mark.parametrize("sample", [
    "decisoes_acordao", "decisoes_decisao", "decisoes_sentenca",
    "results_normal_page_01", "results_normal_page_02", "single_page",
])
def test_cjsg_parse_preenche_relator_e_tipo_decisao(sample):
    """``relator`` vem de ``magistrado`` e ``tipo_decisao`` de ``tipo_teor``, linha a linha."""
    bruto = json.loads(load_sample("tjrn", f"cjsg/{sample}.json"))
    fontes = [hit["_source"] for hit in bruto["hits"]["hits"]]

    df = cjsg_parse_manager([bruto])

    assert fontes
    assert df["relator"].tolist() == [f["magistrado"] for f in fontes]
    assert df["tipo_decisao"].tolist() == [f["tipo_teor"] for f in fontes]
    assert df[["relator", "tipo_decisao"]].notna().all().all()


def _linha(sample: str, indice: int, **troca_no_source) -> dict:
    """A linha ``indice`` do parse do sample, com ``troca_no_source`` aplicada ao ``_source`` antes."""
    bruto = json.loads(load_sample("tjrn", f"cjsg/{sample}.json"))
    bruto["hits"]["hits"][indice]["_source"].update(troca_no_source)
    return cjsg_parse_manager([bruto]).iloc[indice].to_dict()


def test_cjsg_parse_linha_inteira_do_pje():
    """Decisão do PJe: CNJ formatado, julgamento na assinatura do teor (a da ementa vem nula), datas em ``date``."""
    linha = _linha("results_normal_page_01", 0)
    ementa = linha.pop("ementa")

    assert linha == {
        "processo": "0816519-65.2025.8.20.5124",
        "classe": "RECURSO INOMINADO CÍVEL",
        "orgao_julgador": "Gab. do Juiz João Afonso Morais Pordeus",
        "colegiado": "1ª Turma Recursal",
        "relator": "JOAO AFONSO MORAIS PORDEUS",
        "tipo_decisao": "Acórdão",
        "data_julgamento": date(2026, 4, 23),
        "data_publicacao": date(2026, 4, 23),
        "sistema": "PJE",
        "sigiloso": False,
    }
    assert ementa.startswith("RELATOR: JUIZ JOÃO AFONSO MORAIS PORDEUS\nEMENTA: DIREITO PROCESSUAL CIVIL")
    assert "<" not in ementa


def test_cjsg_parse_linha_inteira_do_saj():
    """Decisão do SAJ: número de 11 dígitos como veio, sem ``colegiado`` no ``_source``."""
    linha = _linha("sistema_saj", 0)
    ementa = linha.pop("ementa")

    assert linha == {
        "processo": "20160124897",
        "classe": "Embargos de Declaração em Apelação Cível",
        "orgao_julgador": "1ª Câmara Cível",
        "colegiado": None,
        "relator": "Parte Ficticia 1",
        "tipo_decisao": "Acórdão",
        "data_julgamento": date(2020, 7, 7),
        "data_publicacao": date(2020, 7, 7),
        "sistema": "SAJ",
        "sigiloso": False,
    }
    assert ementa.startswith("EMENTA: PROCESSUAL CIVIL. EMBARGOS DE DECLARAÇÃO.")


def test_cjsg_parse_sentenca_sem_ementa():
    linha = _linha("decisoes_sentenca", 0)

    assert linha["ementa"] is None
    assert linha["processo"] == "0861076-60.2021.8.20.5001"
    assert linha["data_julgamento"] == date(2026, 11, 20)


def test_cjsg_parse_dia_1899_fica_sem_datas():
    """As decisões do SAJ com 30/12/1899 nas três datas (o "zero" do Delphi) vêm sem julgamento e sem publicação."""
    df = cjsg_parse_manager([json.loads(load_sample("tjrn", "cjsg/dia_1899_sem_data.json"))])

    assert len(df) == 10
    assert df["data_julgamento"].isna().all()
    assert df["data_publicacao"].isna().all()
    assert df["processo"].iloc[0] == "20120028287"


@pytest.mark.parametrize("teor", [None, "1899-12-30"])
def test_cjsg_parse_sem_assinatura_do_teor_usa_a_da_ementa(teor):
    """Sem a assinatura do teor, ou com ela no dia que marca a data ausente, a data do julgamento é a da ementa.

    A decisão é a primeira do ``sistema_saj`` (teor e ementa assinados em 07/07/2020) com o teor trocado.
    """
    linha = _linha("sistema_saj", 0, dt_assinatura_teor=teor)

    assert linha["data_julgamento"] == date(2020, 7, 7)
