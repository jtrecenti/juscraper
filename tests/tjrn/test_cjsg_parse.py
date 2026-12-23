"""Testes offline do parser do ``cjsg`` do TJRN sobre samples reais.

O ``_source`` do Elasticsearch do TJRN nao tem ``relator`` nem
``tipo_decisao``: o parser le ``magistrado`` e ``tipo_teor``. Os samples
``decisoes_*`` trazem um tipo de decisao cada (acordao, monocratica e
sentenca); na sentenca, ``magistrado`` e o juiz de 1o grau.

Os ``inteiro_teor_completo_*`` trazem uma decisao cada, com o texto sem cortes;
nos demais, a captura corta ``inteiro_teor`` em 500 caracteres.
"""
import json
import re
from typing import Any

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


def test_inteiro_teor_sai_sem_html_imagem_nem_xml_do_word():
    """O brasao em base64 e o XML do Word, que o HTML da monocratica traz, ficam fora do texto."""
    bruto = _texto_completo("decisao")
    html = bruto["hits"]["hits"][0]["_source"]["inteiro_teor"]
    assert "data:image" in html
    assert "<w:" in html

    texto = cjsg_parse_manager([bruto])["inteiro_teor"].iloc[0]

    assert re.findall(r"</?[a-zA-Z!][^>]*>|data:image|[A-Za-z0-9+/]{100,}", texto) == []
    assert len(texto) < len(html) / 10


@pytest.mark.parametrize("tipo", ["decisao", "sentenca"])
def test_decisao_sem_ementa_sai_com_o_inteiro_teor(tipo):
    """Monocratica e sentenca nao tem ementa: antes da coluna, a linha saia sem texto nenhum."""
    df = cjsg_parse_manager([_texto_completo(tipo)])

    assert df["ementa"].isna().all()
    assert len(df["inteiro_teor"].iloc[0]) > 1000


def test_decisao_sem_o_campo_sai_com_inteiro_teor_vazio():
    """Sem ``inteiro_teor`` na resposta, a linha fica, com ``None`` na coluna."""
    bruto = _texto_completo("sentenca")
    del bruto["hits"]["hits"][0]["_source"]["inteiro_teor"]

    assert cjsg_parse_manager([bruto])["inteiro_teor"].tolist() == [None]


def test_busca_vazia_tambem_traz_a_coluna_inteiro_teor():
    df = cjsg_parse_manager([json.loads(load_sample("tjrn", "cjsg/no_results.json"))])

    assert df.empty
    assert "inteiro_teor" in df.columns
