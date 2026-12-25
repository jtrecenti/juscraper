"""As linhas do ``cjsg_parse`` do TJPI conferidas campo a campo nos samples reais.

Os textos longos (``ementa``, ``resumo``, ``inteiro_teor``) são conferidos pelo
começo, pelo fim e pelo tamanho; os demais campos, pelo valor inteiro.
"""
from datetime import date

import pandas as pd
import pytest

import juscraper as jus
from juscraper.core.html import css_select, element_text, parse_html
from tests._helpers import load_sample

COLUNAS = [
    "processo", "tipo", "classe", "assunto", "relator", "orgao_julgador", "data_publicacao", "ementa", "resumo",
    "inteiro_teor", "id_documento",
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


def test_linha_sem_os_rotulos_tira_a_classe_da_citacao():
    """O inteiro teor sem "CLASSE:" nem "ASSUNTO(S):": a classe vem da citação do fim, e o assunto sai vazio."""
    linha = _tabela("single_page.html").iloc[1]

    assert linha["processo"] == "0750936-73.2024.8.18.0000"
    assert linha["classe"] == "MANDADO DE SEGURANÇA CÍVEL"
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


def test_acordao_traz_a_ementa_inteira_e_o_inteiro_teor_vazio():
    """A busca só traz a ementa do acórdão: ela sai sem o rótulo e a citação, e passa dos itens em algarismo romano."""
    df = _tabela("acordaos.html")

    assert [valor for valor in df["inteiro_teor"] if valor is not None] == []
    assert df["tipo"].tolist() == ["Acórdão de 2º Grau"] * 5
    linha = df.iloc[0]
    assert linha[["processo", "classe", "relator", "orgao_julgador", "data_publicacao", "id_documento"]].tolist() == [
        "0752691-64.2026.8.18.0000",
        "CONFLITO DE COMPETÊNCIA CÍVEL",
        "OLIMPIO JOSE PASSOS GALVAO",
        "4ª Câmara de Direito Público",
        date(2026, 6, 29),
        "33715097",
    ]
    assert linha["ementa"].startswith("DIREITO PROCESSUAL CIVIL. CONFLITO NEGATIVO DE COMPETÊNCIA CÍVEL.")
    assert " IV. DISPOSITIVO " in linha["ementa"]
    assert linha["ementa"].endswith("que não altere a natureza da pretensão deduzida.”")


def test_nada_do_texto_do_acordao_se_perde():
    """O que a busca traz de cada acórdão está em ``ementa`` ou nas colunas da citação."""
    pagina = parse_html(load_sample("tjpi", "cjsg/acordaos.html"))
    textos = [" ".join(element_text(div).split()) for div in css_select(pagina, "div.text-justify div.d-none")]
    df = _tabela("acordaos.html")

    assert len(textos) == len(df) == 5
    for texto, (_, linha) in zip(textos, df.iterrows(), strict=True):
        citacao = (
            f"(TJPI - {linha['classe']} {linha['processo']} - Relator: {linha['relator']} - "
            f"{linha['orgao_julgador']} - Data {linha['data_publicacao']:%d/%m/%Y} )"
        )
        ementa = " ".join(linha["ementa"].split())
        assert texto.removeprefix("Ementa: ").removeprefix("EMENTA ") == f"{ementa} {citacao}"


def test_decisao_terminativa_tem_relator_e_orgao_da_citacao():
    """``relator`` e ``orgao_julgador`` saem também nas decisões terminativas, cujo ``inteiro_teor`` não muda."""
    df = _tabela("results_normal_page_01.html")

    assert df[["relator", "orgao_julgador", "inteiro_teor", "classe"]].notna().all().all()
    assert all(
        relator in texto and orgao in texto
        for relator, orgao, texto in zip(df["relator"], df["orgao_julgador"], df["inteiro_teor"], strict=True)
    )


def _resultado(tipo: str, texto: str, resumo: str = "O TRECHO") -> pd.DataFrame:
    html = (
        f'<div data-controller="clipboard reveal"><span class="badge">{tipo}</span>'
        f'<div class="text-justify">{resumo}<div class="d-none">{texto}</div></div></div>'
    )
    return jus.scraper("tjpi").cjsg_parse([html])


def _citacao(numero: str) -> str:
    return (
        f"\n(TJPI - \n APELAÇÃO CÍVEL\n {numero} -\n Relator: FULANO DE TAL -\n 1ª Câmara - A\n - Data 02/01/2026\n )"
    )


@pytest.mark.parametrize("numero", ["0800346-03.2026.8.18.0042", "2010.0001.001234-5"])
def test_classe_do_acordao_e_a_da_citacao_e_nao_a_de_um_precedente(numero):
    texto = f"EMENTA: CIVIL. Precedente: CLASSE: RECURSO ESPECIAL (123).{_citacao(numero)}"

    linha = _resultado("Acórdão de 2º Grau", texto).iloc[0]

    assert (linha["classe"], linha["relator"], linha["orgao_julgador"]) == (
        "APELAÇÃO CÍVEL", "FULANO DE TAL", "1ª Câmara - A",
    )
    assert linha["ementa"] == "CIVIL. Precedente: CLASSE: RECURSO ESPECIAL (123)."


def test_acordao_so_com_a_citacao_usa_o_trecho_visivel():
    linha = _resultado("Acórdão de 2º Grau", _citacao("0800346-03.2026.8.18.0042")).iloc[0]

    assert linha["ementa"] == linha["resumo"] == "O TRECHO"


def test_acordao_sem_a_citacao_avisa():
    with pytest.warns(UserWarning, match=r"1 acórdão\(s\) sem relator"):
        df = _resultado("Acórdão de 2º Grau", "EMENTA: CIVIL.")

    assert df["ementa"].tolist() == ["CIVIL."]


def test_busca_so_de_sumulas_traz_as_colunas_vazias():
    texto = "Enunciado.\n(TJPI - \n SÚMULA\n 14 -\n Relator: Tribunal Pleno -\n Tribunal Pleno\n )"

    df = _resultado("Súmula de 2º Grau", texto)

    assert list(df.columns) == COLUNAS
    assert df[["classe", "relator", "orgao_julgador"]].isna().all().all()
    assert df["inteiro_teor"].str.startswith("Enunciado.").all()
