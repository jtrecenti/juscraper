"""Linhas inteiras do ``cjsg`` do TJPE, com os valores literais dos samples reais (``tests/tjpe/samples/cjsg``).

Os contratos de ``test_cjsg_contract.py`` conferem as colunas e propriedades da
tabela; aqui cada campo da API é conferido na sua coluna, com o valor que o
sample traz, para que trocar o campo lido ou o nome da coluna reprove.
"""
from __future__ import annotations

import datetime

import pytest

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjpe.parse import cjsg_parse
from tests.tjpe._helpers import sample


def _linha(nome: str, indice: int, **troca: object) -> dict:
    """A linha de ``cjsg_parse`` da decisão ``indice`` do sample ``nome``, com os campos de ``troca`` mudados."""
    item = {**sample(nome)["corpo"][indice], **troca}
    linha: dict = cjsg_parse([{"total": 1, "jurisprudencias": [item]}]).iloc[0].to_dict()
    return linha


def _sem_textos(linha: dict) -> dict:
    return {k: v for k, v in linha.items() if k not in ("ementa", "acordao", "decisao")}


def test_acordao_fisico_com_ementa():
    """Acórdão físico (16ª decisão da página 1): número antigo, ementa, acórdão e dispositivo em ``decisao``."""
    linha = _linha("results_normal_page_01", 15)

    assert _sem_textos(linha) == {
        "processo": "0001119-80.2014.8.17.0640",
        "numero_antigo": "390094500",
        "classe": "Agravo Interno Cível",
        "assunto": "Indenização por Dano Moral",
        "relator": "Márcio Fernando de Aguiar Silva",
        "orgao_julgador": "1ª Câmara Regional de Caruaru - 2ª Turma",
        "instancia": "segundo_grau",
        "data_julgamento": datetime.date(2016, 3, 10),
        "data_publicacao": datetime.date(2016, 4, 4),
        # A API grava a data sem a hora nesta decisão.
        "data_hora_julgamento": None,
        "data_hora_publicacao": None,
        "meio_tramitacao": "FISICO",
        "tipo_decisao": "acordao",
        "id_documento": "15142281",
    }
    assert linha["ementa"].startswith(
        "DIREITO CIVIL, PROCESSUAL CIVIL E CONSUMIDOR. RECURSO DE AGRAVO CONTRA DECISÃO MONOCRÁTICA"
    )
    assert linha["ementa"].endswith("Recurso de Agravo a que se nega provimento por unanimidade de votos.")
    assert len(linha["ementa"]) == 1199
    assert linha["acordao"].startswith("PRIMEIRA CÂMARA REGIONAL DE CARUARU - SEGUNDA TURMA\nAgravo na Apelação nº")
    assert len(linha["acordao"]) == 1460
    assert linha["decisao"] == (
        "À unanimidade de votos, foi negado provimento ao recurso, nos termos do voto do Desembargador Relator."
    )


def test_acordao_eletronico_sem_as_marcas_da_busca():
    """Acórdão eletrônico (2ª decisão da página 1): o texto sai sem ``<mark>`` e sem nada no lugar dele."""
    linha = _linha("results_normal_page_01", 1)

    assert _sem_textos(linha) == {
        "processo": "0012390-38.2013.8.17.8201",
        "numero_antigo": None,
        "classe": "RECURSO INOMINADO CÍVEL",
        "assunto": "Direito de Imagem",
        "relator": "ABELARDO TADEU DA SILVA SANTOS",
        "orgao_julgador": "3º Gabinete da 2ª Turma Recursal do I Colégio Recursal da Capital",
        "instancia": "turma_recursal",
        "data_julgamento": datetime.date(2016, 3, 10),
        "data_publicacao": datetime.date(2016, 3, 10),
        "data_hora_julgamento": datetime.datetime.fromisoformat("2016-03-10T16:16:26.717000"),
        "data_hora_publicacao": datetime.datetime.fromisoformat("2016-03-10T16:16:25.894000"),
        "meio_tramitacao": "ELETRONICO",
        "tipo_decisao": "acordao",
        "id_documento": "212296",
    }
    assert linha["ementa"] is None
    assert linha["decisao"] is None
    # No sample: "indeniza&ccedil;&atilde;o por <mark>dano</mark> <mark>moral</mark> no importe".
    assert "uma indenização por dano moral no importe de R$ 6000,00, além da obrigação" in linha["acordao"]
    assert linha["acordao"].startswith("Tribunal de Justiça de Pernambuco\nPoder Judiciário\nSexta Turma Recursal\n")
    assert len(linha["acordao"]) == 1261


def test_monocratica_traz_o_texto_em_decisao():
    linha = _linha("monocraticas", 0)

    assert _sem_textos(linha) == {
        "processo": "0008419-69.2023.8.17.2001",
        "numero_antigo": None,
        "classe": "APELAÇÃO CÍVEL",
        "assunto": "Perdas e Danos",
        "relator": "ALBERTO NOGUEIRA VIRGINIO",
        "orgao_julgador": "Gabinete da 1ª  Vice Presidência Segundo Grau",
        "instancia": "segundo_grau",
        "data_julgamento": datetime.date(2025, 3, 10),
        "data_publicacao": datetime.date(2025, 3, 10),
        "data_hora_julgamento": datetime.datetime.fromisoformat("2025-03-10T14:57:23.881000"),
        "data_hora_publicacao": datetime.datetime.fromisoformat("2025-03-10T14:57:23.798000"),
        "meio_tramitacao": "ELETRONICO",
        "tipo_decisao": "monocratica",
        "id_documento": "2698697",
    }
    assert linha["ementa"] is None
    assert linha["acordao"] is None
    assert linha["decisao"].startswith(
        "Tribunal de Justiça de Pernambuco\nPoder Judiciário\nGabinete do Des. Frederico Ricardo de Almeida Neves\n"
    )
    assert len(linha["decisao"]) == 1221


def test_tipo_de_decisao_fora_dos_conhecidos_sai_como_veio():
    """``tipoSentenca`` diferente de ``A`` e ``D`` sai como a API o deu, como diz ``_TIPO_DECISAO``."""
    assert _linha("monocraticas", 0, tipoSentenca="X")["tipo_decisao"] == "X"
    assert _linha("monocraticas", 0, tipoSentenca=None)["tipo_decisao"] is None


@pytest.mark.parametrize("pagina", [[], None, "erro"], ids=["lista", "nulo", "texto"])
def test_pagina_que_nao_e_objeto_levanta_pagina_inesperada(pagina):
    """A página que não é objeto JSON levanta ``PaginaInesperadaError`` do TJPE, e não ``AttributeError``."""
    with pytest.raises(PaginaInesperadaError, match="jurisprudencias") as erro:
        cjsg_parse([pagina])

    assert erro.value.tribunal == "TJPE"
    assert erro.value.etapa == "cjsg_parse"
