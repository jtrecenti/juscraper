"""Testes offline do parser do ``cjsg`` do TJRN sobre samples reais.

O ``_source`` do Elasticsearch do TJRN nao tem ``relator`` nem
``tipo_decisao``: o parser le ``magistrado`` e ``tipo_teor``. Os samples
``decisoes_*`` trazem um tipo de decisao cada (acordao, monocratica e
sentenca); na sentenca, ``magistrado`` e o juiz de 1o grau. No 2o grau do SAJ,
o ``relator`` sai do texto (#1275), e os ``relator_saj_*`` trazem uma decisao
por lugar em que o texto o diz.

Os ``inteiro_teor_completo_*`` trazem uma decisao cada, com o texto sem cortes;
nos demais, a captura corta ``inteiro_teor`` em 500 caracteres.
"""
import json
import re
from datetime import date, datetime
from typing import Any

import pandas as pd
import pytest

from juscraper.courts.tjrn.parse import cjsg_parse_manager
from tests._helpers import load_sample


@pytest.mark.parametrize("sample", [
    "decisoes_acordao", "decisoes_decisao", "decisoes_sentenca",
    "results_normal_page_01", "results_normal_page_02", "single_page",
])
def test_cjsg_parse_preenche_relator_e_tipo_decisao(sample):
    """``relator`` vem de ``magistrado`` e ``tipo_decisao`` de ``tipo_teor``, linha a linha."""
    tipos = {"Acórdão": "acordao", "Decisão": "monocratica", "Sentença": "sentenca"}
    bruto = json.loads(load_sample("tjrn", f"cjsg/{sample}.json"))
    fontes = [hit["_source"] for hit in bruto["hits"]["hits"]]

    df = cjsg_parse_manager([bruto])

    assert fontes
    assert df["relator"].tolist() == [f["magistrado"] for f in fontes]
    assert df["tipo_decisao_portal"].tolist() == [f["tipo_teor"] for f in fontes]
    assert df["tipo_decisao"].tolist() == [tipos[f["tipo_teor"]] for f in fontes]
    assert df[["relator", "tipo_decisao"]].notna().all().all()


def _texto_completo(tipo: str) -> Any:
    return json.loads(load_sample("tjrn", f"cjsg/inteiro_teor_completo_{tipo}.json"))


@pytest.mark.parametrize(("tipo", "comeco", "fim"), [
    (
        "acordao_pje",
        "PODER JUDICIÁRIO\nTRIBUNAL DE JUSTIÇA DO ESTADO DO RIO GRANDE DO NORTE\nSEGUNDA CÂMARA CÍVEL\n",
        "\nDesembargadora Berenice Capuxú\nRelatora\nNatal/RN, 16 de novembro de 2026.",
    ),
    (
        "acordao_saj",
        "VAZIO\nEmbargos de Declaracao em Apelacao Civel\nDes. Joao Reboucas\n3ª Camara Civel\n",
        "\nPoder Judiciario\nTribunal de Justica do Estado do Rio Grande do Norte\n1",
    ),
    (
        "decisao",
        "PODER JUDICIÁRIO\nTRIBUNAL DE JUSTIÇA DO ESTADO DO RIO GRANDE DO NORTE\n",
        "\nNatal, data na assinatura digital.\nDesembargador João Rebouças\nRelator",
    ),
    (
        "sentenca",
        "PODER JUDICIÁRIO DO ESTADO DO RIO GRANDE DO NORTE\n2ª VARA DE EXECUÇÃO FISCAL E TRIBUTÁRIA\n",
        "\nALBA PAULO DE AZEVEDO\nJuíza de Direito",
    ),
], ids=["acordao_pje", "acordao_saj", "decisao", "sentenca"])
def test_inteiro_teor_sai_do_comeco_ao_fim_em_paragrafos(tipo, comeco, fim):
    """O texto completo sai em ``inteiro_teor``, com um paragrafo por linha (#226)."""
    df = cjsg_parse_manager([_texto_completo(tipo)])

    assert len(df) == 1
    texto = df["inteiro_teor"].iloc[0]
    assert texto.startswith(comeco)
    assert texto.endswith(fim)
    if tipo in {"decisao", "sentenca"}:  # sem ementa: antes da coluna, a linha saía sem texto nenhum
        assert df["ementa"].isna().all()


def test_inteiro_teor_sai_sem_html_imagem_nem_xml_do_word():
    """O brasao em base64 e o XML do Word, que o HTML da monocratica traz, ficam fora do texto."""
    bruto = _texto_completo("decisao")
    html = bruto["hits"]["hits"][0]["_source"]["inteiro_teor"]
    assert "data:image" in html
    assert "<w:" in html

    texto = cjsg_parse_manager([bruto])["inteiro_teor"].iloc[0]

    assert re.findall(r"</?[a-zA-Z!][^>]*>|data:image|[A-Za-z0-9+/]{100,}", texto) == []
    assert len(texto) < len(html) / 10


def test_decisao_sem_o_campo_sai_com_inteiro_teor_vazio():
    """Sem ``inteiro_teor`` na resposta, a linha fica, com ``None`` na coluna."""
    bruto = _texto_completo("sentenca")
    del bruto["hits"]["hits"][0]["_source"]["inteiro_teor"]

    assert cjsg_parse_manager([bruto])["inteiro_teor"].tolist() == [None]


def _linha(sample: str, indice: int, **troca_no_source) -> dict:
    """A linha ``indice`` do parse do sample, com ``troca_no_source`` aplicada ao ``_source`` antes."""
    bruto = json.loads(load_sample("tjrn", f"cjsg/{sample}.json"))
    bruto["hits"]["hits"][indice]["_source"].update(troca_no_source)
    return cjsg_parse_manager([bruto]).iloc[indice].to_dict()


def test_cjsg_parse_linha_inteira_do_pje():
    """Decisão do PJe: CNJ formatado, julgamento na assinatura do teor (a da ementa vem nula), datas em ``date``."""
    linha = _linha("results_normal_page_01", 0)
    ementa = linha.pop("ementa")
    assert linha.pop("inteiro_teor")

    assert linha == {
        "processo": "0816519-65.2025.8.20.5124",
        "classe": "RECURSO INOMINADO CÍVEL",
        "orgao_julgador": "Gab. do Juiz João Afonso Morais Pordeus",
        "colegiado": "1ª Turma Recursal",
        "instancia": "turma_recursal",
        "relator": "JOAO AFONSO MORAIS PORDEUS",
        "tipo_decisao": "acordao",
        "tipo_decisao_portal": "Acórdão",
        "data_julgamento": date(2026, 4, 23),
        "data_hora_julgamento": pd.NaT,
        "data_publicacao": date(2026, 4, 23),
        # ``2026-04-23T12:27:39.016Z``, em UTC.
        "data_hora_publicacao": datetime.fromisoformat("2026-04-23T09:27:39.016"),
        "sistema": "PJE",
        "sigiloso": False,
        "id_documento": "38138257",
    }
    assert ementa.startswith("RELATOR: JUIZ JOÃO AFONSO MORAIS PORDEUS\nEMENTA: DIREITO PROCESSUAL CIVIL")
    assert "<" not in ementa


def test_cjsg_parse_linha_inteira_do_saj():
    """Decisão do SAJ: número de 11 dígitos como veio, sem ``colegiado`` no ``_source``."""
    linha = _linha("sistema_saj", 0)
    ementa = linha.pop("ementa")
    assert linha.pop("inteiro_teor")

    assert linha == {
        "processo": "20160124897",
        "classe": "Embargos de Declaração em Apelação Cível",
        "orgao_julgador": "1ª Câmara Cível",
        "colegiado": None,
        "instancia": "segundo_grau",
        "relator": "Des. Claudio Santos",
        "tipo_decisao": "acordao",
        "tipo_decisao_portal": "Acórdão",
        "data_julgamento": date(2020, 7, 7),
        "data_hora_julgamento": pd.NaT,
        "data_publicacao": date(2020, 7, 7),
        "data_hora_publicacao": pd.NaT,
        "sistema": "SAJ",
        "sigiloso": False,
        "id_documento": "2271339",
    }
    assert ementa.startswith("EMENTA: PROCESSUAL CIVIL. EMBARGOS DE DECLARAÇÃO.")


def test_pje_sem_colegiado_sai_sem_instancia():
    """O gabinete não diz a turma: sem o colegiado, a linha da 1ª Turma Recursal não vira decisão do Tribunal."""
    assert pd.isna(_linha("results_normal_page_01", 0, colegiado=None)["instancia"])


def test_cjsg_parse_hora_em_utc_sai_no_dia_e_na_hora_de_brasilia():
    """``2026-11-20T01:30:40.805Z`` é 22:30 de 19/11 em Brasília, o dia que o portal mostra.

    A assinatura sem hora (``2026-11-20``) fica como veio: no 1º grau, é o dia em UTC.
    """
    linha = _linha("grau_1", 9)

    assert linha["data_publicacao"] == date(2026, 11, 19)
    assert linha["data_hora_publicacao"] == datetime.fromisoformat("2026-11-19T22:30:40.805")
    assert linha["data_julgamento"] == date(2026, 11, 20)
    assert linha["data_hora_julgamento"] is pd.NaT


def test_cjsg_parse_assinatura_com_hora_sai_em_data_hora_julgamento():
    """No 2º grau, a assinatura do teor tem a hora (``2026-11-20T18:37:08.614Z``)."""
    linha = _linha("decisoes_decisao", 0)

    assert linha["data_julgamento"] == date(2026, 11, 20)
    assert linha["data_hora_julgamento"] == datetime.fromisoformat("2026-11-20T15:37:08.614")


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


@pytest.mark.parametrize(("sample", "relator"), [
    ("inteiro_teor_completo_acordao_saj", "Des. Joao Reboucas"),  # a marcação <nmRelator>
    # a linha "Relator:" do cabeçalho, e não a assinatura, abreviada ("Sulamita B. Pacheco")
    ("relator_saj_cabecalho", "Desembargadora Sulamita Bezerra Pacheco (convocada)"),
    ("relator_saj_cabecalho_com_hifen", "Juiz Virgílio Fernandes (Convocado)"),  # "Relator - ", das decisões antigas
    ("relator_saj_assinatura", "Desembargador Aderson Silvino"),  # o nome antes de "Relator", no fim
    ("relator_saj_sem_relator", None),  # ato da Presidência, sem relator
])
def test_relator_do_saj_sai_do_texto_e_nao_do_magistrado(sample, relator):
    """No 2º grau do SAJ, o ``magistrado`` do índice é outra pessoa: o relator vem do texto (#1275)."""
    bruto = json.loads(load_sample("tjrn", f"cjsg/{sample}.json"))

    linha = cjsg_parse_manager([bruto]).iloc[0]

    assert linha["relator"] == relator
    assert bruto["hits"]["hits"][0]["_source"]["magistrado"] not in {relator, None}


def test_relator_do_saj_no_cabecalho_com_hifen():
    """Nas decisões antigas do SAJ (2006), o rótulo leva travessão ("Relator - Juiz FULANO"), e o relator sai dele.

    Sem o corpo, a assinatura, que traz o mesmo nome, não conta.
    """
    bruto = json.loads(load_sample("tjrn", "cjsg/relator_saj_cabecalho_com_hifen.json"))
    fonte = bruto["hits"]["hits"][0]["_source"]
    fonte["inteiro_teor"] = fonte["inteiro_teor"].split("DECISÃO")[0]

    assert cjsg_parse_manager([bruto]).iloc[0]["relator"] == "Juiz Virgílio Fernandes (Convocado)"


def test_relator_do_saj_em_toda_linha_da_busca():
    """Os acórdãos do SAJ da busca trazem o relator na marcação, e nenhum é o ``magistrado``."""
    bruto = json.loads(load_sample("tjrn", "cjsg/sistema_saj.json"))

    df = cjsg_parse_manager([bruto])

    assert df["relator"].notna().all()
    assert not (df["relator"] == [hit["_source"]["magistrado"] for hit in bruto["hits"]["hits"]]).any()
