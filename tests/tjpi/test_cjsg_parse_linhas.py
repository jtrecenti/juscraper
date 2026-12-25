"""As linhas do ``cjsg_parse`` do TJPI conferidas campo a campo nos samples reais.

Os textos longos (``ementa``, ``resumo``, ``inteiro_teor``) são conferidos pelo
começo, pelo fim e pelo tamanho; os demais campos, pelo valor inteiro.
"""
from datetime import date

import pandas as pd

import juscraper as jus
from tests._helpers import load_sample

COLUNAS = [
    "processo", "tipo", "classe", "assunto", "data_publicacao", "ementa", "resumo", "inteiro_teor", "id_documento",
]
TIPO = "Decisão Terminativa de 2º Grau"
# O fim do inteiro teor, com a quebra de linha e a indentação que o portal põe antes da data.
FIM_DA_DECISAO_02_09_2025 = "Turma Recursal\n                  - Data 02/09/2025\n                )"


def _tabela(sample: str) -> pd.DataFrame:
    return jus.scraper("tjpi").cjsg_parse([load_sample("tjpi", f"cjsg/{sample}")])


def _texto(valor: str, comeco: str, fim: str, tamanho: int) -> None:
    assert valor.startswith(comeco), valor[:200]
    assert valor.endswith(fim), valor[-200:]
    assert len(valor) == tamanho


def test_colunas_na_ordem_com_a_data_convertida():
    """As colunas principais vêm primeiro, nessa ordem, e ``data_publicacao`` vira ``date``."""
    df = _tabela("results_normal_page_01.html")

    assert list(df.columns) == COLUNAS
    assert df["data_publicacao"].tolist() == [date(2025, 9, 2)] * 25
    assert df["tipo"].tolist() == [TIPO] * 25


def test_id_documento_e_o_do_link_da_decisao():
    """``id_documento`` é o número de ``/jurisprudences/<id>/public``, um por decisão, na ordem da página."""
    pagina = _tabela("results_normal_page_01.html")
    unica = _tabela("single_page.html")

    assert pagina["id_documento"].nunique() == 25
    assert (unica["processo"].iloc[0], unica["id_documento"].iloc[0]) == ("0760057-62.2023.8.18.0000", "23406620")


def test_linha_com_ementa_rotulada_em_maiusculas():
    """"EMENTA:" em maiúsculas: a ementa vai do rótulo, sem ele, até o fim do inteiro teor."""
    linha = _tabela("results_normal_page_01.html").iloc[2]

    assert linha[["processo", "tipo", "classe", "assunto", "data_publicacao"]].tolist() == [
        "0011481-65.2013.8.18.0021", TIPO, "RECURSO INOMINADO CÍVEL", "Direito de Imagem", date(2025, 9, 2),
    ]
    _texto(
        linha["ementa"],
        "AGRAVO DE INSTRUMENTO. CUMPRIMENTO SENTENÇA. AUSÊNCIA DE INTIMAÇÃO PESSOAL COM AVISO DE RECEBIMENTO.",
        FIM_DA_DECISAO_02_09_2025,
        1857,
    )
    _texto(
        linha["resumo"],
        "poder judiciário tribunal de justiça do estado do piauí GABINETE DO 2ª Cadeira da 2ª Turma Recursal",
        "sob pena de multa diária no valor de R$ 100,00 (cem reais) ...",
        1005,
    )
    _texto(
        linha["inteiro_teor"],
        "poder judiciário tribunal de justiça do estado do piauí GABINETE DO 2ª Cadeira da 2ª Turma Recursal",
        FIM_DA_DECISAO_02_09_2025,
        3536,
    )


def test_ementa_cortada_no_primeiro_item_em_algarismo_romano():
    """A ementa para antes de ". I. ", o primeiro item do relatório."""
    linha = _tabela("results_normal_page_01.html").iloc[17]

    assert linha[["processo", "classe", "assunto"]].tolist() == [
        "0800995-24.2024.8.18.0046", "APELAÇÃO CÍVEL", "Empréstimo consignado",
    ]
    _texto(
        linha["ementa"],
        "DIREITO PROCESSUAL CIVIL. APELAÇÃO CÍVEL. AÇÃO DECLARATÓRIA DE NULIDADE DE NEGÓCIO JURÍDICO",
        "SENTENÇA MANTIDA. RECURSO DESPROVIDO MONOCRATICAMENTE",
        404,
    )


def test_ementa_sem_item_romano_atravessa_as_quebras_de_linha():
    """Sem item em algarismo romano, a ementa vai até o fim do inteiro teor, com as quebras de linha dele."""
    linha = _tabela("results_normal_page_01.html").iloc[5]

    assert linha[["processo", "classe", "assunto"]].tolist() == [
        "0802237-49.2024.8.18.0068",
        "APELAÇÃO CÍVEL",
        "Defeito, nulidade ou anulação, Indenização por Dano Moral, Empréstimo consignado, Repetição do Indébito",
    ]
    _texto(
        linha["ementa"],
        "APELAÇÃO CÍVEL – AÇÃO DECLARATÓRIA DE INEXISTÊNCIA DE DÉBITO C/C REPETIÇÃO DE INDÉBITO",
        "Especializada Cível\n                  - Data 02/09/2025\n                )",
        10975,
    )


def test_linha_sem_rotulo_de_ementa_usa_o_texto_visivel():
    """Sem "Ementa:" no inteiro teor, a ementa é o ``resumo``, o trecho visível com as reticências do corte.

    As palavras em volta dos termos destacados (``<mark>``) saem separadas, como na página.
    """
    linha = _tabela("single_page.html").iloc[0]

    assert linha[["processo", "tipo", "classe", "assunto", "data_publicacao"]].tolist() == [
        "0760057-62.2023.8.18.0000",
        TIPO,
        "AGRAVO DE INSTRUMENTO",
        "Aquisição, Usucapião Extraordinária, Liminar",
        date(2025, 3, 6),
    ]
    _texto(
        linha["resumo"],
        "poder judiciário tribunal de justiça do estado do piauí GABINETE Desembargador FERNANDO LOPES E SILVA NETO",
        "por ausência de interesse recursal. 2 - Recurso prejudicado. ...",
        669,
    )
    assert linha["ementa"] == linha["resumo"]
    _texto(
        linha["inteiro_teor"],
        "poder judiciário tribunal de justiça do estado do piauí GABINETE Desembargador FERNANDO LOPES E SILVA NETO",
        "Especializada Cível\n                  - Data 06/03/2025\n                )",
        4770,
    )


def test_linha_sem_classe_nem_assunto_no_inteiro_teor():
    """O inteiro teor sem "CLASSE:" nem "ASSUNTO(S):" deixa as duas colunas vazias."""
    linha = _tabela("single_page.html").iloc[1]

    assert linha["processo"] == "0750936-73.2024.8.18.0000"
    assert pd.isna(linha["classe"])
    assert pd.isna(linha["assunto"])
    assert linha["data_publicacao"] == date(2024, 5, 24)


def test_classe_sem_o_codigo_e_assunto_sem_colchetes():
    """``CLASSE: X (120)`` vira ``X``, e ``ASSUNTO(S): [a]``, ``a`` (a linha 0 confere a lista com vírgulas)."""
    linha = _tabela("single_page.html").iloc[4]

    assert (linha["classe"], linha["assunto"]) == ("MANDADO DE SEGURANÇA CÍVEL", "Benfeitorias")


def test_ementa_rotulada_na_pagina_unica():
    """"EMENTA:" no meio do inteiro teor, numa decisão sem classe nem assunto no texto."""
    linha = _tabela("single_page.html").iloc[3]

    assert linha[["processo", "data_publicacao"]].tolist() == ["0019084-31.2010.8.18.0140", date(2022, 8, 26)]
    _texto(
        linha["resumo"],
        "Vistos etc., Trata-se de Apelação Cível, interposta pela IMOBILIÁRIA LOURIVAL PARENTE., contra decisão",
        "sob pena de não conhecimento do Apelo (id nº. 5399570). ...",
        988,
    )
    _texto(
        linha["ementa"],
        "APELAÇÃO CÍVEL. PEDIDO DE JUSTIÇA GRATUITA. INTIMAÇÃO PARA COMPROVAÇÃO DOS REQUISITOS.",
        "Especializada Cível\n                  - Data 26/08/2022\n                )",
        6015,
    )
