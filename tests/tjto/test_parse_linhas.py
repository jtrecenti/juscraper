"""Linhas inteiras do parser do TJTO contra os samples reais, valor a valor.

Os outros testes do parser conferem colunas soltas (``relator`` não vazio, o
número de linhas); aqui cada coluna sai do HTML capturado: o número do processo
como o portal o formata (com o hífen, que a expressão sem ``-`` cortaria), o ``uuid``
do botão da ementa, o link do eproc e as datas convertidas.
"""

import re
from datetime import date

import pytest

from juscraper.courts.tjto.parse import cjsg_parse_manager
from tests._helpers import load_sample

LINHAS = {
    # 2º grau, acórdão: o rótulo do magistrado é "Relator", com espaços em volta no HTML.
    "cjsg/single_page.html": {
        "processo": "0043223-68.2022.8.27.2729",
        "uuid": "72cc322fd3fa8951141eee7e3cdd5e4d",
        "classe": "Apelação Cível",
        "tipo_julgamento": "Apelação",
        "assunto": "Fixação, Alimentos, Família, DIREITO CIVIL",
        "competencia": "TURMAS DAS CAMARAS CIVEIS",
        "instancia": "segundo_grau",
        "tipo_decisao": "acordao",
        "relator": "JACQUELINE ADORNO DE LA CRUZ BARBOSA",
        "data_autuacao": date(2025, 8, 26),
        "data_julgamento": date(2025, 12, 3),
        "processo_link": "https://eproc2.tjto.jus.br/consulta_publica/2G/processo/00432236820228272729/",
    },
    "cjsg/decisoes_single_page.html": {
        "processo": "0043223-68.2022.8.27.2729",
        "uuid": "b38943196c84633d6e61389335437366",
        "classe": "Apelação Cível",
        "tipo_julgamento": "Decisão - Não-Admissão - Recurso Especial - Vice-Presidência",
        "assunto": "Fixação, Alimentos, Família, DIREITO CIVIL",
        "competencia": "TURMAS DAS CAMARAS CIVEIS",
        "instancia": "segundo_grau",
        "tipo_decisao": "monocratica",
        "relator": "JACQUELINE ADORNO DE LA CRUZ BARBOSA",
        "data_autuacao": date(2025, 8, 26),
        "data_julgamento": date(2026, 6, 23),
        "processo_link": "https://eproc2.tjto.jus.br/consulta_publica/2G/processo/00432236820228272729/",
    },
    # 1º grau: o magistrado vem como "Juiz" e o link aponta para o eproc1.
    "cjpg/sentencas_page_01.html": {
        "processo": "0002320-71.2025.8.27.2733",
        "uuid": "20085663d70160ae63cd714987af3ea8",
        "classe": "Despejo por Falta de Pagamento Cumulado Com Cobrança",
        "tipo_julgamento": "Julgamento - Com Resolução do Mérito - Procedência em Parte",
        "assunto": "Despejo por Inadimplemento, Locação de Imóvel, Espécies de Contratos, Obrigações, DIREITO CIVIL",
        "competencia": "CIVEL",
        "instancia": None,
        "tipo_decisao": "sentenca",
        "relator": "LUCIANA COSTA AGLANTZAKIS",
        "data_autuacao": date(2025, 11, 19),
        "data_julgamento": date(2026, 10, 20),
        "processo_link": "https://eproc1.tjto.jus.br/consulta_publica/1G/processo/00023207120258272733/",
    },
}


@pytest.mark.parametrize("sample", list(LINHAS))
def test_primeira_linha_inteira_do_sample(sample):
    tabela = cjsg_parse_manager([load_sample("tjto", sample)])

    # O texto, longo, tem os testes de ``test_parse_texto.py``.
    assert tabela.iloc[0].drop(["ementa", "inteiro_teor"]).to_dict() == LINHAS[sample]


_CNJ = re.compile(r"\d{7}-\d{2}\.\d{4}\.8\.27\.\d{4}")
_SAMPLES_COM_RESULTADOS = [
    "cjpg/results_normal_page_01.html",
    "cjpg/results_normal_page_02.html",
    "cjpg/sentencas_page_01.html",
    "cjpg/single_page.html",
    "cjsg/decisoes_turmas_recursais.html",
    "cjsg/duas_instancias.html",
    "cjsg/decisoes_single_page.html",
    "cjsg/results_normal_page_01.html",
    "cjsg/results_normal_page_02.html",
    "cjsg/single_page.html",
]


@pytest.mark.parametrize("sample", _SAMPLES_COM_RESULTADOS)
def test_todo_documento_traz_o_processo_cnj_e_o_link_do_mesmo_processo(sample):
    """Em todo documento dos samples, o número CNJ inteiro, e o link do eproc com os mesmos dígitos."""
    tabela = cjsg_parse_manager([load_sample("tjto", sample)])

    assert len(tabela) > 0
    for processo, uuid, link in tabela[["processo", "uuid", "processo_link"]].itertuples(index=False):
        assert _CNJ.fullmatch(processo), processo
        assert re.sub(r"\D", "", processo) in link
        assert re.fullmatch(r"[0-9a-f]{32}", uuid)
