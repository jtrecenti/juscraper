"""``cjsg_parse`` do TJRJ: linhas inteiras comparadas com os valores dos samples reais."""
import copy
import datetime as dt

import pytest

import juscraper as jus
from juscraper.courts.tjrj.parse import cjsg_parse
from tests._helpers import SEM_TZSET, fuso_local
from tests.tjrj._cjsg import xhr_payload

_EMENTA_USUCAPIAO = (
    "AGRAVOS INTERNOS EM APELAÇÕES CÍVEIS. DUAS AÇÕES DE USUCAPIÃO ESPECIAL COLETIVA AJUIZADAS POR ASSOCIAÇÃO DE "
    "MORADORES.\n"
    "REUNIÃO DOS PROCESSOS POR CONEXÃO. SENTENÇA UNA ABRANGENDO OS DOIS FEITOS, QUE INDEFERIU AS INICIAIS E JULGOU "
    "EXTINTOS OS PROCESSOS, POR DESCUMPRIMENTO DA DETERMINAÇÃO JUDICIAL DE EMENDA. IRRESIGNAÇÃO DA ASSOCIAÇÃO AUTORA.\n"
    "AGRAVO INTERNO INTERPOSTO PELA EMPRESA RÉ CONTRA DECISÃO QUE INDEFERIU O REQUERIMENTO DE REDISTRIBUIÇÃO DOS "
    "PROCESSOS À 13ª CÂMARA CÍVEL.\n"
    "APELAÇÃO INTERPOSTA EM PRIMEIRO GRAU DE JURISDIÇÃO NA MESMA DATA EM QUE DISTRIBUÍDO PEDIDO AUTÔNOMO DE CONCESSÃO "
    "DE EFEITO SUSPENSIVO À 13ª CÂMARA CÍVEL. RECURSO QUE APENAS APÓS O OFERECIMENTO DE CONTRARRAZÕES PERANTE O JUÍZO "
    "'A QUO' FOI REMETIDO À DISTRIBUIÇÃO PERANTE O TRIBUNAL DE JUSTIÇA. RECONHECIMENTO DA PREVENÇÃO DAQUELE ÓRGÃO "
    "FRACIONÁRIO.\n"
    "DECLINIO DE COMPETÊNCIA EM FAVOR DA 13ª CÂMARA CÍVEL.\n"
    "PROVIMENTO DO AGRAVO INTERNO."
)

_COLUNAS = [
    "cod_documento", "processo", "numero_antigo", "competencia", "classe", "tipo_documento",
    "orgao_julgador", "relator", "data_julgamento", "data_publicacao", "ementa",
    "arq_ged", "segredo_justica", "instancia", "tipo_decisao", "decisoes",
]


def _pagina(arquivo: str) -> dict:
    """O objeto ``d`` do sample, que é o que o ``cjsg_download`` devolve por página."""
    pagina: dict = xhr_payload(arquivo)["d"]
    return pagina


def _so_um_campo_de_cada_par(pagina: dict) -> dict:
    """Cada documento com só um campo de cada par que o portal manda com o mesmo conteúdo.

    O primeiro fica sem os de reserva (``Processo``, ``DescrRecurso``, ``Texto``); o segundo, sem os principais
    (``NumProcCnj``, ``Classe``, ``TextoSemFormat``), e com ``DtHrPubl`` na data zero, que vale como ausente.
    """
    primeiro, segundo = pagina["DocumentosConsulta"]
    primeiro.update(Processo=None, DescrRecurso=None, Texto=None)
    segundo.update(NumProcCnj=None, Classe=None, TextoSemFormat=None, DtHrPubl="/Date(0)/")
    return pagina


@pytest.mark.parametrize(
    "variante", [lambda pagina: pagina, _so_um_campo_de_cada_par], ids=["sample", "so_um_campo_de_cada_par"]
)
def test_linhas_inteiras_da_pagina_unica(variante):
    r"""As duas linhas do sample real, com a ementa em parágrafos (``\r\n`` do portal vira ``\n``).

    Saem iguais com qualquer um dos dois campos de cada par que o portal repete (número, classe e ementa).
    """
    df = jus.scraper("tjrj").cjsg_parse([variante(_pagina("xhr_single_page.json"))])

    assert list(df.columns) == _COLUNAS
    comum = {
        "competencia": None,  # quem a põe na página é o download
        "classe": "APELAÇÃO",
        "tipo_documento": "Acórdão",
        "orgao_julgador": "DECIMA QUINTA CAMARA DE DIREITO PRIVADO (ANTIGA 20ª CÂMARA CÍVEL)",
        "relator": "Des(a). RENATO LIMA CHARNAUX SERTA",
        "data_julgamento": dt.date(2022, 6, 22),
        # O portal manda o ``DtHrPubl`` da linha como ``DateTime.MinValue``; a data está em ``Decisoes``.
        "data_publicacao": dt.date(2022, 6, 24),
        "ementa": _EMENTA_USUCAPIAO,
        "segredo_justica": False,
        "instancia": "segundo_grau",
        "tipo_decisao": "acordao",
    }
    assert df.drop(columns="decisoes").to_dict("records") == [
        {
            "cod_documento": 4665698,
            "processo": "0257396-79.2019.8.19.0001",
            "numero_antigo": "2021.001.33883",
            "arq_ged": "00041513928E430A13C831D318CEACC632F0C5120A2B4722",
            **comum,
        },
        {
            "cod_documento": 4665697,
            "processo": "0257373-36.2019.8.19.0001",
            "numero_antigo": "2021.001.33893",
            "arq_ged": "0004CCB8442FD50DDB736CD51D29FE136CCAC5120A2B3A3B",
            **comum,
        },
    ]


def test_linha_inteira_da_primeira_pagina_pelo_metodo_publico():
    """Primeira linha de ``xhr_page_01.json`` pelo ``cjsg_parse`` do raspador; a ementa, pelo começo e pelo fim."""
    df = jus.scraper("tjrj").cjsg_parse([_pagina("xhr_page_01.json"), _pagina("xhr_page_02.json")])

    assert len(df) == 20
    linha = df.iloc[0].to_dict()
    ementa = linha.pop("ementa")
    assert [d["cod_documento"] for d in linha.pop("decisoes")] == [5424661, 5448958, 5571864]
    assert linha == {
        "cod_documento": 5424661,
        "processo": "0102877-76.2024.8.19.0000",
        "numero_antigo": "2024002151230",
        "competencia": None,
        "classe": "AGRAVO DE INSTRUMENTO",
        "arq_ged": "00045E578F122AC9E2ECEEB690FB226B5F50C51819294406",
        "segredo_justica": False,
        "instancia": "segundo_grau",
        "tipo_decisao": "monocratica",
        "tipo_documento": "Decisão monocrática",
        "orgao_julgador": "PRIMEIRA CAMARA DE DIREITO PRIVADO (ANTIGA 8ª CÂMARA CÍVEL)",
        "relator": "Des(a). AUGUSTO ALVES MOREIRA JUNIOR",
        "data_julgamento": dt.date(2024, 12, 21),
        "data_publicacao": dt.date(2025, 1, 9),
    }
    assert ementa.startswith("AGRAVO DE INSTRUMENTO. DECISÃO PROFERIDA SOB A ÉGIDE DO NOVO CÓDIGO DE PROCESSO CIVIL")
    assert ementa.endswith("COM FUNDAMENTO NO ARTIGO 932, INCISO III DO CÓDIGO DE PROCESSO CIVIL.")
    assert len(ementa) == 1635
    # A primeira linha da página 2 vem depois das 10 da página 1.
    assert df.iloc[10]["cod_documento"] == 5422391
    assert df.iloc[10]["processo"] == "0002328-82.2011.8.19.0010"


def test_decisoes_do_processo_com_a_da_linha_primeiro():
    """A busca é de 2024 e a linha, de 2022: a decisão que casou com ela é a segunda da lista."""
    pagina = _pagina("xhr_single_page.json")
    linha = cjsg_parse([pagina]).iloc[0]
    decisoes = linha["decisoes"]

    assert decisoes[0] == {campo: linha[campo] for campo in decisoes[0]}
    assert [(d["cod_documento"], d["data_julgamento"], d["data_publicacao"]) for d in decisoes] == [
        (4665698, dt.date(2022, 6, 22), dt.date(2022, 6, 24)),
        (5144814, dt.date(2024, 3, 6), dt.date(2024, 3, 11)),
        (5412825, dt.date(2024, 12, 4), dt.date(2024, 12, 13)),
    ]
    assert {"CodDoc": 5144814} in pagina["ResultConsulta"]
    assert [d["arq_ged"] for d in decisoes] == [d["ArqGed"] for d in pagina["DocumentosConsulta"][0]["Decisoes"]]
    assert decisoes[2]["ementa"].startswith("EMBARGOS DE DECLARAÇÃO.")
    assert not any("<b" in d["ementa"] for d in decisoes)


def test_decisao_em_segredo_sai_sem_arq_ged_na_lista():
    """O segredo da decisão esconde a chave dela; o do resultado, a de todas as decisões dele."""
    pagina = _pagina("xhr_single_page.json")
    primeiro, segundo = pagina["DocumentosConsulta"]
    primeiro["Decisoes"][1]["IndSegJust"] = True
    segundo["IndSegJust"] = True

    decisoes = cjsg_parse([pagina])["decisoes"]

    assert [[d["arq_ged"] is None for d in lista] for lista in decisoes] == [[False, True, False], [True] * 3]


def test_na_turma_recursal_a_decisao_da_lista_tem_a_chave_do_voto_como_a_linha():
    df = cjsg_parse([_pagina("xhr_turma_recursal.json")])

    assert [lista[0]["arq_ged"] for lista in df["decisoes"]] == list(df["arq_ged"])


def test_sem_publicacao_na_propria_decisao_a_data_fica_vazia():
    """A data de outra decisão do processo não vale para a linha."""
    pagina = _pagina("xhr_single_page.json")
    pagina["DocumentosConsulta"][0]["Decisoes"][0]["DtHrPubl"] = "/Date(-62135589600000)/"

    assert cjsg_parse([pagina])["data_publicacao"].tolist() == [None, dt.date(2022, 6, 24)]


def test_dia_da_decisao_assinada_a_noite_e_o_de_brasilia():
    """O ``DtHrMov`` real da decisão 5424657 é 20/12/2024 às 21h01 em Brasília, já dia 21 em UTC."""
    linha = cjsg_parse([_pagina("xhr_page_02.json")]).set_index("cod_documento").loc[5424657]

    assert linha["data_julgamento"] == linha["decisoes"][0]["data_julgamento"] == dt.date(2024, 12, 20)


def test_documento_sem_numero_cnj_nem_texto_sem_formatacao_usa_os_campos_de_reserva():
    """Os itens de ``Decisoes`` do sample real vêm sem ``NumProcCnj`` e sem ``TextoSemFormat``.

    São documentos do mesmo tipo do portal: ``processo`` sai de ``Processo``, a
    ementa sai de ``Texto`` sem o destaque ``<b class="negritoDestacado">`` da
    busca, e ``DtHrPubl`` traz a data de publicação (``TemDataPublicacao: true``).
    """
    pagina = _pagina("xhr_single_page.json")
    decisao = pagina["DocumentosConsulta"][0]["Decisoes"][0]
    assert decisao["NumProcCnj"] is None
    assert decisao["TextoSemFormat"] is None
    assert '<b class="negritoDestacado">' in decisao["Texto"]

    df = cjsg_parse([{"DocumentosConsulta": [decisao]}])

    assert df.to_dict("records") == [
        {
            "cod_documento": 4665698,
            "processo": "0257396-79.2019.8.19.0001",
            "numero_antigo": "2021.001.33883",
            "arq_ged": "00041513928E430A13C831D318CEACC632F0C5120A2B4722",
            "competencia": None,
            "classe": None,
            "tipo_documento": "Acórdão",
            "orgao_julgador": None,
            "relator": None,
            "data_julgamento": dt.date(2022, 6, 22),
            "data_publicacao": dt.date(2022, 6, 24),
            "ementa": _EMENTA_USUCAPIAO,
            "segredo_justica": False,
            "instancia": "segundo_grau",
            "tipo_decisao": "acordao",
            "decisoes": [],
        }
    ]


def test_documento_sem_texto_sai_com_ementa_vazia():
    """Sem ``TextoSemFormat`` nem ``Texto``, a ementa é ``""``, e não ``None``."""
    pagina = _pagina("xhr_single_page.json")
    documento = copy.deepcopy(pagina["DocumentosConsulta"][0])
    documento["TextoSemFormat"] = None
    documento["Texto"] = None

    df = cjsg_parse([{"DocumentosConsulta": [documento]}])

    assert df["ementa"].tolist() == [""]
    assert df["processo"].tolist() == ["0257396-79.2019.8.19.0001"]


@pytest.mark.parametrize("vazia", [None, {}], ids=["none", "dict_vazio"])
def test_pagina_vazia_na_lista_nao_corta_as_seguintes(vazia):
    df = cjsg_parse([vazia, _pagina("xhr_single_page.json")])

    assert df["cod_documento"].tolist() == [4665698, 4665697]


@SEM_TZSET
def test_data_de_julgamento_nao_depende_do_fuso_da_maquina(monkeypatch):
    """``/Date(1734750000000)/`` é 21/12/2024 03:00 UTC (meia-noite em Brasília): é 21/12 em qualquer fuso local.

    Lida no fuso da máquina, em Honolulu (UTC-10) seria 20/12.
    """
    with fuso_local(monkeypatch, "Pacific/Honolulu"):
        df = cjsg_parse([_pagina("xhr_page_01.json")])

    assert df["data_julgamento"].iloc[0] == dt.date(2024, 12, 21)
