"""Linhas inteiras do parser do TJMT contra os samples reais, valor a valor.

Os testes de ``test_cjsg_parse.py`` conferem algumas colunas de um resultado
escrito à mão; aqui cada coluna sai do JSON capturado, para que trocar a chave
lida (``nomeRelator``, ``numeroUnicoFormatado``...) ou a forma da ementa
reprove algum teste.
"""

import json
from datetime import date

import pandas as pd
import pytest

from juscraper.courts.tjmt.client import TJMTScraper
from juscraper.courts.tjmt.parse import CJSG_COLUMNS, cjsg_parse
from tests._helpers import load_sample


def _pagina(nome: str) -> dict:
    pagina: dict = json.loads(load_sample("tjmt", f"cjsg/{nome}"))
    return pagina


# ``janela_publicacao.json``, resultado 5: todos os campos preenchidos, e a ementa com ``<br/>`` e destaques.
LINHA_JANELA = {
    "id": 274256380,
    "tipo": "Acordao",
    "tipo_decisao": "acordao",
    "ementa": (
        "RECURSO INOMINADO. INDENIZAÇÃO POR DANOS MORAIS. PROTESTO INDEVIDO. DÉBITO PAGO. DANO MORAL IN RE IPSA. "
        "QUANTUM ARBITRADO EM ATENÇÃO AO CRITÉRIO DA RAZOABILIDADE. RECURSO CONHECIDO E DESPROVIDO.\n"
        "1. Hipótese em que houve a realização do protesto mesmo após o pagamento do débito, em análise dos "
        "documentos constantes nos autos.\n"
        "2. O protesto indevido configura o dano moral puro.\n"
        "3. O valor arbitrado na origem a título de dano moral atende o critério da razoabilidade, o quadro "
        "fático-probatório e a dupla finalidade da condenação. .\n"
        "4. Sentença mantida. Recurso conhecido e desprovido."
    ),
    # A captura corta ``documento`` em 500 caracteres, que são a imagem do brasão, sem texto.
    "inteiro_teor": None,
    "observacao": (
        "(TJ-MT, RECURSO INOMINADO 1040038-17.2024.8.11.0001, Relator(a) EDSON DIAS REIS, SEGUNDA TURMA "
        "RECURSAL, Julgado em 10/03/2025, Publicado em 14/03/2025)"
    ),
    "processo": "1040038-17.2024.8.11.0001",
    "classe": "RECURSO INOMINADO",
    "assunto": "Liminar",
    "tipo_acao": "DIREITO PROCESSUAL CIVIL E DO TRABALHO (8826) \\ Tutela Provisória (9192) \\ Liminar (9196)",
    "tipo_processo": "Cível",
    "relator": "EDSON DIAS REIS",
    "redator_designado": None,
    "orgao_julgador": "SEGUNDA TURMA RECURSAL",
    "sigla_classe_feito": None,
    "data_julgamento": "2025-03-10T00:00:00",
    "data_publicacao": "2025-03-14T17:03:41.299",
    "data_hora_julgamento": "2025-03-10T00:00:00",
    "data_hora_publicacao": "2025-03-14T17:03:41.299",
    # A API manda "Segunda", e o órgão diz a turma.
    "instancia": "turma_recursal",
    "origem": "PJe",
    "julgamento": "Não-Provimento",
    "uuid": "52496419-cc61-4609-a48c-c9f175930b58",
}

# ``monocraticas_publicacao_0001.json``, resultado 0: ``conteudo`` nulo e ``dataPublicacao`` 01/01/0001.
LINHA_MONOCRATICA = {
    "id": 84541950,
    "tipo": "DecisaoMonocratica",
    "tipo_decisao": "monocratica",
    "ementa": "",
    "inteiro_teor": None,
    "observacao": (
        "(TJ-MT, RECURSO INOMINADO 1014877-78.2019.8.11.0001, Relator(a) JORGE ALEXANDRE MARTINS FERREIRA, "
        "Turma Recursal Única, Julgado em 26/04/2021, Publicado em 01/01/0001)"
    ),
    "processo": "1014877-78.2019.8.11.0001",
    "classe": "RECURSO INOMINADO",
    "assunto": "Descontos Indevidos",
    "tipo_acao": (
        "DIREITO ADMINISTRATIVO E OUTRAS MATÉRIAS DE DIREITO PÚBLICO (9985) \\ Servidor Público Civil (10219) "
        "\\ Sistema Remuneratório e Benefícios (10288) \\ Descontos Indevidos (10296)"
    ),
    "tipo_processo": "Cível",
    "relator": "JORGE ALEXANDRE MARTINS FERREIRA",
    "redator_designado": None,
    "orgao_julgador": "Turma Recursal Única",
    "sigla_classe_feito": None,
    "data_julgamento": "2021-04-26T21:54:06.253",
    "data_publicacao": "0001-01-01T00:00:00",
    "data_hora_julgamento": "2021-04-26T21:54:06.253",
    "data_hora_publicacao": "0001-01-01T00:00:00",
    # A API manda "Segunda", e o órgão diz a turma.
    "instancia": "turma_recursal",
    "origem": "PJe",
    "julgamento": "Desistência",
    "uuid": "8db4cc4f-4c7b-46e7-a90b-52b4db4060d2",
}


def test_cjsg_parse_le_o_resultado_inteiro_do_sample():
    """Cada coluna, com a ementa sem HTML e com as quebras de ``<br/>``."""
    assert cjsg_parse([_pagina("janela_publicacao.json")])[5] == LINHA_JANELA


def test_cjsg_parse_separa_os_paragrafos_da_ementa_em_texto_puro():
    """``results_normal_page_01.json``, resultado 0: a ementa sem tags, com os parágrafos só em quebras de linha."""
    assert cjsg_parse([_pagina("results_normal_page_01.json")])[0]["ementa"] == (
        "APELAÇÕES - AÇÃO DE INDENIZAÇÃO POR DANO MORAL E MATERIAL - INSCRIÇÃO INDEVIDA NA SERASA - DANO MORAL IN RE "
        "IPSA - REDUÇÃO - DEVIDA - DANO MATERIAL - AUSÊNCIA DE PROVA EFETIVA - SENTENÇA REFORMADA PARA REDUZIR O DANO "
        "MORAL - RECURSO DOS AUTORES DESPROVIDO - RECURSO DO BANCO - PARCIALMENTE PROVIDO\n"
        "O apontamento em protesto indevido de título, porquanto desprovido de comprovação da pactuação, configura ato "
        "gerador de dano moral, que prescinde de comprovação por decorrer do próprio fato (dano in re ipsa).\n"
        "Para o arbitramento do dano moral, leva-se em conta as circunstâncias do caso concreto, as condições das "
        "partes, o grau de culpa e, principalmente, a finalidade do dano moral, que é a de compensar o dano ocorrido, "
        "bem como inibir a conduta abusiva.\n"
        "O dano material depende da prova inequívoca."
    )


def test_cjsg_parse_le_a_monocratica_sem_conteudo_e_sem_data_de_publicacao():
    assert cjsg_parse([_pagina("monocraticas_publicacao_0001.json")])[0] == LINHA_MONOCRATICA


def test_dataframe_publico_converte_as_datas_e_esvazia_01_01_0001():
    """No DataFrame de ``cjsg_parse``, as datas viram ``date``, com a hora em ``data_hora_*``; 01/01/0001 sai ``NaT``.

    O pandas 3 lê 01/01/0001 como data válida: sem o esvaziamento, ela sairia como ``date(1, 1, 1)``.
    """
    janela = _pagina("janela_publicacao.json")
    tabela = TJMTScraper().cjsg_parse([janela, _pagina("monocraticas_publicacao_0001.json")])
    primeira_monocratica = len(cjsg_parse([janela]))

    assert list(tabela.columns) == list(CJSG_COLUMNS)
    assert tabela.iloc[5].to_dict() == {
        **LINHA_JANELA,
        "data_julgamento": date(2025, 3, 10),
        "data_publicacao": date(2025, 3, 14),
        "data_hora_julgamento": pd.Timestamp("2025-03-10T00:00:00"),
        "data_hora_publicacao": pd.Timestamp("2025-03-14T17:03:41.299"),
    }
    assert tabela.iloc[primeira_monocratica].to_dict() == {
        **LINHA_MONOCRATICA,
        "data_julgamento": date(2021, 4, 26),
        "data_publicacao": pd.NaT,
        "data_hora_julgamento": pd.Timestamp("2021-04-26T21:54:06.253"),
        "data_hora_publicacao": pd.NaT,
    }


def _sem_resultados() -> dict:
    """``no_results.json``, a resposta real de uma busca vazia, para alterar só o campo em teste."""
    return _pagina("no_results.json")


@pytest.mark.parametrize(
    ("alterar", "mensagem"),
    [
        (lambda pagina: pagina.update(value=[]), "value como objeto JSON"),
        (lambda pagina: pagina["value"].update(resultados=None), "value.resultados como lista"),
    ],
    ids=["value-nao-e-objeto", "resultados-nao-e-lista"],
)
def test_resposta_de_sucesso_sem_a_lista_levanta_type_error_que_diz_o_campo(alterar, mensagem):
    """Com ``success`` e sem ``errorMessage``, falta a lista: o erro diz qual campo, em vez de vir vazio."""
    pagina = _sem_resultados()
    alterar(pagina)

    with pytest.raises(TypeError, match=mensagem):
        cjsg_parse([pagina])


def test_pagina_ou_resultado_que_nao_e_objeto_levanta_type_error():
    pagina = _sem_resultados()
    pagina["value"]["resultados"] = ["não é objeto"]

    with pytest.raises(TypeError, match="Resposta do TJMT deve ser um objeto JSON"):
        cjsg_parse(["não é objeto"])
    with pytest.raises(TypeError, match="Resultado do TJMT deve ser um objeto JSON"):
        cjsg_parse([pagina])
