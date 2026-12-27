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
    "processo", "tipo", "tipo_decisao", "classe", "assunto", "relator", "orgao_julgador", "instancia",
    "data_publicacao", "ementa", "resumo", "inteiro_teor", "id_documento",
]
TIPO = "Decisão Terminativa de 2º Grau"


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
    assert df["tipo_decisao"].tolist() == ["monocratica"] * 25


def test_id_documento_e_o_do_link_da_decisao():
    """``id_documento`` é o número de ``/jurisprudences/<id>/public``, um por decisão, na ordem da página."""
    pagina = _tabela("results_normal_page_01.html")
    unica = _tabela("single_page.html")

    assert pagina["id_documento"].nunique() == 25
    assert (unica["processo"].iloc[0], unica["id_documento"].iloc[0]) == ("0760057-62.2023.8.18.0000", "23406620")


def test_ementa_de_precedente_nao_e_a_da_decisao():
    """A única "EMENTA:" do texto é a do julgado citado ("Nesse sentido: EMENTA: ..."): ``ementa`` sai vazia."""
    linha = _tabela("results_normal_page_01.html").iloc[2]

    assert linha[["processo", "tipo", "classe", "assunto", "data_publicacao"]].tolist() == [
        "0011481-65.2013.8.18.0021", TIPO, "RECURSO INOMINADO CÍVEL", "Direito de Imagem", date(2025, 9, 2),
    ]
    assert "Nesse sentido: EMENTA: AGRAVO DE INSTRUMENTO." in linha["inteiro_teor"]
    assert linha["ementa"] is None
    _texto(
        linha["resumo"],
        "poder judiciário tribunal de justiça do estado do piauí GABINETE DO 2ª Cadeira da 2ª Turma Recursal",
        "sob pena de multa diária no valor de R$ 100,00 (cem reais) ...",
        1005,
    )
    _texto(
        linha["inteiro_teor"],
        "poder judiciário tribunal de justiça do estado do piauí GABINETE DO 2ª Cadeira da 2ª Turma Recursal",
        "Turma Recursal\n                  - Data 02/09/2025\n                )",
        3536,
    )


@pytest.mark.parametrize(("sample", "posicao", "processo", "limites"), [
    pytest.param(
        "results_normal_page_01.html", 19, "0823761-80.2024.8.18.0140",
        ("DIREITO PROCESSUAL CIVIL. APELAÇÃO CÍVEL. AÇÃO DECLARATÓRIA DE INEXISTÊNCIA",
         "Rel. Des. Cândido José da Fonte Saraiva de Moraes, j. 10.11.2022.", 2820), id="rotulo-e-itens-romanos",
    ),
    pytest.param(
        "results_normal_page_01.html", 5, "0802237-49.2024.8.18.0068",
        ("APELAÇÃO CÍVEL – AÇÃO DECLARATÓRIA DE INEXISTÊNCIA DE DÉBITO C/C REPETIÇÃO DE INDÉBITO",
         "SENTENÇA DE IMPROCEDÊNCIA MANTIDA – RECURSO DESPROVIDO.", 383), id="rotulo-sem-itens-romanos",
    ),
    pytest.param(
        "results_normal_page_02.html", 9, "0804151-88.2024.8.18.0088",
        ("APELAÇÃO CÍVEL. CIVIL. PROCESSUAL CIVIL. AÇÃO DECLARATÓRIA DE NULIDADE",
         "ao objeto da demanda. 3. Recurso conhecido e provido.", 924), id="sem-rotulo-e-com-precedente-rotulado",
    ),
    pytest.param(
        "single_page.html", 0, "0760057-62.2023.8.18.0000",
        ("AGRAVO DE INSTRUMENTO. AÇÃO DE REIVINDICATÓRIA. PROLAÇÃO DE SENTENÇA",
         "por ausência de interesse recursal. 2 - Recurso prejudicado.", 314), id="sem-rotulo-nem-titulo",
    ),
    pytest.param(
        "single_page.html", 3, "0019084-31.2010.8.18.0140",
        ("APELAÇÃO CÍVEL. PEDIDO DE JUSTIÇA GRATUITA. INTIMAÇÃO PARA COMPROVAÇÃO DOS REQUISITOS.",
         "DESERÇÃO. NÃO CONHECIMENTO DO APELO.", 260), id="corpo-aberto-por-vistos",
    ),
])
def test_ementa_propria_inteira_e_sem_o_corpo(sample, posicao, processo, limites):
    """A ementa da decisão vai até o título, o relatório ou a frase que abre o corpo."""
    linha = _tabela(sample).iloc[posicao]

    assert linha["processo"] == processo
    _texto(linha["ementa"], *limites)


def test_decisao_sem_ementa_a_deixa_vazia_e_mantem_o_resumo():
    """Do título, o texto passa direto ao relatório: o trecho que a página mostra fica só em ``resumo``."""
    linha = _tabela("results_normal_page_02.html").iloc[8]

    assert linha["processo"] == "0808436-04.2024.8.18.0031"
    assert linha["ementa"] is None
    assert linha["resumo"].endswith(" ...")


@pytest.mark.parametrize(("texto", "ementa"), [
    pytest.param("PARTES S.A.   EMENTA: CIVIL. 1. Trata-se de X. 2. Nego.   RELATÓRIO Y.",
                 "CIVIL. 1. Trata-se de X. 2. Nego.", id="trata-se-num-item-da-ementa"),
    pytest.param("PARTES S.A.   EMENTA: CIVIL. RELATÓRIO TÉCNICO. DECISÃO MONOCRÁTICA. PROVIDO.  Vistos etc.",
                 "CIVIL. RELATÓRIO TÉCNICO. DECISÃO MONOCRÁTICA. PROVIDO.", id="titulos-citados-na-ementa"),
    pytest.param("PARTES S.A.   EMENTA: CIVIL. I - Trata-se de X.  DECISÃO MONOCRÁTICA MANTIDA.   TRATA-SE de Y.",
                 "CIVIL. I - Trata-se de X.  DECISÃO MONOCRÁTICA MANTIDA.", id="titulo-em-frase-da-ementa"),
    pytest.param("PARTES S.A.   DECISÃO TERMINATIVA:   EMENTA: CIVIL. PROVIDO.   Cuidam os autos de X.",
                 "CIVIL. PROVIDO.", id="titulo-com-dois-pontos"),
    pytest.param("Ementa: CIVIL. PROVIDO. DECISÃO TERMINATIVA Trata-se de X.", "CIVIL. PROVIDO.",
                 id="rotulo-abre-o-texto"),
    pytest.param("PARTES S.A.   DECISÃO TERMINATIVA   Em análise, cito:   EMENTA: PENAL.   Vistos.", None,
                 id="corpo-sem-frase-de-abertura"),
    pytest.param("PARTES S.A.   APELAÇÃO CÍVEL. DOCUMENTOS VISTOS. PROVIDA.   DECISÃO O autor apela.",
                 "APELAÇÃO CÍVEL. DOCUMENTOS VISTOS. PROVIDA.", id="decisao-seguida-de-frase"),
    pytest.param("PARTES S.A.   DECISÃO O autor apelou. Assim o STJ.   EMENTA: PENAL.   Trata-se de X.", None,
                 id="precedente-depois-de-decisao-seguida-de-frase"),
    pytest.param("PODER JUDICIÁRIO. ESTADO DO PIAUÍ   DECISÃO TERMINATIVA   Vistos.", None,
                 id="cabecalho-em-maiusculas"),
    pytest.param("PARTES S.A.   EMENTA: CIVIL. PROVIDO. Sem corpo que se reconheça.", None, id="sem-o-fim"),
])
def test_limites_da_ementa(texto, ementa):
    assert _resultado(TIPO, texto)["ementa"].iloc[0] == ementa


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


def test_acordao_so_com_a_citacao_fica_sem_ementa():
    linha = _resultado("Acórdão de 2º Grau", _citacao("0800346-03.2026.8.18.0042")).iloc[0]

    assert (linha["ementa"], linha["resumo"]) == (None, "O TRECHO")


def test_acordao_sem_a_citacao_avisa():
    with pytest.warns(UserWarning, match=r"1 acórdão\(s\) sem relator"):
        df = _resultado("Acórdão de 2º Grau", "EMENTA: CIVIL.")

    assert df["ementa"].tolist() == ["CIVIL."]


def test_busca_so_de_sumulas_traz_as_colunas_vazias():
    texto = "Enunciado.\n(TJPI - \n SÚMULA\n 14 -\n Relator: Tribunal Pleno -\n Tribunal Pleno\n )"

    df = _resultado("Súmula de 2º Grau", texto)

    assert list(df.columns) == COLUNAS
    assert df[["classe", "relator", "orgao_julgador", "instancia", "ementa"]].isna().all().all()
    assert df["tipo_decisao"].tolist() == ["sumula"]
    assert df["inteiro_teor"].str.startswith("Enunciado.").all()
