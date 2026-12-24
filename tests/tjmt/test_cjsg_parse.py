"""Testes do parser e do DataFrame público do TJMT."""
import json
from datetime import date, datetime

import pandas as pd
import pytest

from juscraper.courts.tjmt.client import TJMTScraper
from juscraper.courts.tjmt.parse import CJSG_COLUMNS, cjsg_parse
from tests._helpers import load_sample


def _resultado(tipo: str, *, nulo: bool = False) -> dict:
    return {
        "idDocumento": 123 if tipo == "Acordao" else 456,
        "id": f"uuid-{tipo}",
        "tipo": tipo,
        "conteudo": "<p>Ementa <strong>com destaque</strong>.</p>",
        "observacao": None if nulo else "Observação",
        "numeroUnicoFormatado": "0000000-00.2024.8.11.0001",
        "nomeClasse": "APELAÇÃO CÍVEL",
        "assunto": None if nulo else "Dano moral",
        "tipoAcao": "DIREITO CIVIL",
        "tipoProcesso": "Cível",
        "nomeRelator": None if nulo else "RELATOR TESTE",
        "nomeRedatorDesignado": None,
        "nomeCamara": "PRIMEIRA CÂMARA",
        "nomeClasseEsferaProcessual": "CÂMARAS ISOLADAS CÍVEIS DE DIREITO PRIVADO",
        "dataJulgamento": "2024-01-02T03:04:05.123",
        "dataPublicacao": None if nulo else "2024-01-03T00:00:00",
        "instancia": "Segunda",
        "origem": "PJe",
        "descricaoJulgamento": "UNÂNIME",
    }


def _pagina(*resultados: dict) -> dict:
    return {
        "success": True,
        "errorMessage": None,
        "value": {"resultados": list(resultados)},
    }


def test_parser_mapeia_acordao_e_decisao_para_as_colunas():
    registros = cjsg_parse([_pagina(_resultado("Acordao"), _resultado("DecisaoMonocratica"))])

    assert list(registros[0]) == list(CJSG_COLUMNS)
    assert registros[0]["id"] == 123
    assert registros[0]["uuid"] == "uuid-Acordao"
    assert registros[0]["classe"] == "APELAÇÃO CÍVEL"
    assert registros[0]["orgao_julgador"] == "PRIMEIRA CÂMARA"
    assert registros[0]["tipo_acao"] == "DIREITO CIVIL"
    assert registros[0]["sigla_classe_feito"] is None
    assert registros[0]["julgamento"] == "UNÂNIME"
    assert registros[0]["ementa"] == "Ementa com destaque."
    assert registros[1]["id"] == 456
    assert registros[1]["uuid"] == "uuid-DecisaoMonocratica"
    assert registros[1]["tipo"] == "DecisaoMonocratica"


@pytest.mark.parametrize(
    ("tipo", "campos", "inteiro_teor"),
    [
        # O acórdão sem ``documento`` não recebe a ementa de ``conteudo`` como texto inteiro.
        ("Acordao", {}, None),
        ("Acordao", {"documento": ""}, None),
        ("Acordao", {"documento": "<p>Acórdão.</p><p>É como voto.</p>"}, "Acórdão.\nÉ como voto."),
        ("DecisaoMonocratica", {}, "Ementa com destaque."),
        # Se a monocrática trouxer ``documento``, é ele o texto inteiro.
        ("DecisaoMonocratica", {"documento": "<p>Decisão.</p>"}, "Decisão."),
        ("DecisaoMonocratica", {"conteudo": None}, None),
    ],
    ids=[
        "acordao-sem-documento",
        "acordao-documento-vazio",
        "acordao-com-documento",
        "monocratica-com-conteudo",
        "monocratica-com-documento",
        "monocratica-sem-texto",
    ],
)
def test_de_onde_vem_o_inteiro_teor(tipo, campos, inteiro_teor):
    """``documento`` nos acórdãos; nas monocráticas, ``conteudo``, que é a decisão inteira (#1328)."""
    assert cjsg_parse([_pagina(_resultado(tipo) | campos)])[0]["inteiro_teor"] == inteiro_teor


def test_cjsg_preserva_colunas_converte_datas_e_nulos(mocker):
    scraper = TJMTScraper()
    mocker.patch.object(
        scraper,
        "cjsg_download",
        return_value=[_pagina(_resultado("Acordao", nulo=True))],
    )

    dataframe = scraper.cjsg("termo", paginas=1)

    assert isinstance(dataframe, pd.DataFrame)
    assert list(dataframe.columns) == list(CJSG_COLUMNS)
    assert dataframe.loc[0, "id"] == 123
    assert pd.api.types.is_integer_dtype(dataframe["id"])
    assert dataframe.loc[0, "data_julgamento"] == date(2024, 1, 2)
    assert pd.isna(dataframe["data_publicacao"].loc[0])
    assert pd.isna(dataframe.loc[0, "observacao"])


def test_cjsg_converte_datas_com_fusos_mistos_para_o_horario_de_brasilia(mocker):
    """Com fuso, o dia e a hora são os de Brasília; sem fuso, como escritos."""
    primeiro = _resultado("Acordao")
    primeiro["dataJulgamento"] = "2024-01-02T23:30:00-03:00"
    primeiro["dataPublicacao"] = "2024-01-03T00:30:00+02:00"
    segundo = _resultado("DecisaoMonocratica")
    segundo["dataJulgamento"] = "2024-01-04T12:00:00"
    segundo["dataPublicacao"] = "2024-01-05T00:00:00Z"
    terceiro = _resultado("Acordao")
    terceiro["dataJulgamento"] = "data inválida"
    terceiro["dataPublicacao"] = None
    scraper = TJMTScraper()
    mocker.patch.object(
        scraper,
        "cjsg_download",
        return_value=[_pagina(primeiro, segundo, terceiro)],
    )

    dataframe = scraper.cjsg("termo", paginas=1)

    assert dataframe["data_julgamento"].tolist()[:2] == [date(2024, 1, 2), date(2024, 1, 4)]
    # 00:30 em +02:00 é 19:30 da véspera em Brasília; 00:00 em UTC, 21:00 da véspera.
    assert dataframe["data_publicacao"].tolist()[:2] == [date(2024, 1, 2), date(2024, 1, 4)]
    horas = [datetime.fromisoformat(texto) for texto in ("2024-01-02T23:30", "2024-01-04T12:00")]
    assert dataframe["data_hora_julgamento"].tolist()[:2] == horas
    horas = [datetime.fromisoformat(texto) for texto in ("2024-01-02T19:30", "2024-01-04T21:00")]
    assert dataframe["data_hora_publicacao"].tolist()[:2] == horas
    assert pd.isna(dataframe["data_julgamento"].loc[2])
    assert pd.isna(dataframe.loc[2, "data_publicacao"])


@pytest.mark.parametrize(
    ("amostra", "julgamento", "publicacao"),
    [
        ("results_normal_page_01.json", date(2017, 7, 19), date(2017, 7, 24)),
        ("janela_publicacao.json", date(2025, 3, 10), date(2025, 3, 13)),
    ],
)
def test_cjsg_parse_preserva_datas_dos_formatos_do_portal(amostra, julgamento, publicacao):
    pagina = json.loads(load_sample("tjmt", f"cjsg/{amostra}"))
    tabela = TJMTScraper().cjsg_parse([pagina])

    assert tabela.loc[0, "data_julgamento"] == julgamento
    assert tabela.loc[0, "data_publicacao"] == publicacao


def test_cjsg_parse_meia_noite_de_cuiaba_sai_a_uma_hora_de_brasilia():
    """O sample grava a data antiga como a meia-noite de Cuiabá (``2017-07-19T00:00:00-04:00``): 01:00 em Brasília."""
    tabela = TJMTScraper().cjsg_parse([json.loads(load_sample("tjmt", "cjsg/results_normal_page_01.json"))])

    assert tabela.loc[0, "data_hora_julgamento"] == datetime.fromisoformat("2017-07-19T01:00")
    assert tabela.loc[0, "data_hora_publicacao"] == datetime.fromisoformat("2017-07-24T01:00")


def test_cjsg_parse_le_so_o_iso_estrito():
    primeiro = _resultado("Acordao")
    primeiro["dataJulgamento"] = "2024-02-30T00:00:00"
    primeiro["dataPublicacao"] = "2024-02-29T25:00:00-03:00"
    segundo = _resultado("Acordao")
    segundo["dataJulgamento"] = "2024/02/29"
    segundo["dataPublicacao"] = "2024-03-01T00:01:00.1234567+02:00"

    tabela = TJMTScraper().cjsg_parse([_pagina(primeiro, segundo)])

    assert tabela.loc[0, ["data_julgamento", "data_publicacao"]].isna().all()
    # Fora do ISO, a data sai vazia, como em todo conversor do formato ("Datas na saída" do CONTRIBUTING).
    assert tabela["data_julgamento"].isna()[1]
    # Com fuso, o dia e a hora de Brasília: 00:01 em +02:00 é 19:01 da véspera.
    assert tabela.loc[1, "data_publicacao"] == date(2024, 2, 29)
    assert tabela.loc[1, "data_hora_publicacao"] == datetime.fromisoformat("2024-02-29T19:01:00.123456")


def test_cjsg_publico_processa_decisao_monocratica(mocker):
    scraper = TJMTScraper()
    mocker.patch.object(
        scraper,
        "cjsg_download",
        return_value=[_pagina(_resultado("DecisaoMonocratica"))],
    )

    dataframe = scraper.cjsg(
        "termo",
        paginas=1,
        tipo_consulta="DecisaoMonocratica",
    )

    assert list(dataframe.columns) == list(CJSG_COLUMNS)
    assert dataframe.loc[0, "tipo"] == "DecisaoMonocratica"
    assert dataframe.loc[0, "id"] == 456


def test_cjsg_vazio_preserva_as_colunas(mocker):
    scraper = TJMTScraper()
    mocker.patch.object(scraper, "cjsg_download", return_value=[_pagina()])

    dataframe = scraper.cjsg("termo", paginas=1)

    assert dataframe.empty
    assert list(dataframe.columns) == list(CJSG_COLUMNS)


@pytest.mark.parametrize(
    "resposta",
    [
        {"success": False, "errorMessage": "falha", "value": {"resultados": []}},
        {"success": False, "errorMessage": None, "value": {"resultados": []}},
        {"success": True, "errorMessage": "falha", "value": {"resultados": []}},
    ],
)
def test_parser_rejeita_resposta_de_erro_em_vez_de_busca_vazia(resposta):
    with pytest.raises(ValueError, match=r"(falha|erro)"):
        cjsg_parse([resposta])


@pytest.mark.parametrize(
    "resposta",
    [{}, {"value": {}}, {"value": {"resultados": None}}],
)
def test_parser_rejeita_resposta_malformada(resposta):
    with pytest.raises(
        (TypeError, ValueError), match=r"indica falha|value.resultados|value como"
    ):
        cjsg_parse([resposta])


@pytest.mark.parametrize("tipo_consulta", ["Acordao", "DecisaoMonocratica"])
def test_cjsg_parse_com_tipo_consulta_avisa_a_deprecacao_e_le_igual(tipo_consulta):
    """``tipo_consulta`` em ``cjsg_parse`` não muda a tabela e emite ``DeprecationWarning``."""
    paginas = [json.loads(load_sample("tjmt", "cjsg/results_normal_page_01.json"))]
    tjmt = TJMTScraper()

    with pytest.warns(DeprecationWarning, match=r"cjsg_parse\(tipo_consulta=\.\.\.\) não tem efeito"):
        com_tipo = tjmt.cjsg_parse(paginas, tipo_consulta=tipo_consulta)

    pd.testing.assert_frame_equal(com_tipo, tjmt.cjsg_parse(paginas))
