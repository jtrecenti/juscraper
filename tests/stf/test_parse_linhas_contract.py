"""Valores das linhas do parser do STF, conferidos com os literais dos samples reais."""
from __future__ import annotations

import json
from typing import Any

import pytest

from juscraper.core.base import _tabela_normalizada
from juscraper.courts.stf.parse import parse_contagem, parse_decisoes, tabela_de_decisoes, validate_search_response
from tests._helpers import load_sample


def _resposta(sample: str) -> Any:
    return json.loads(load_sample("stf", sample))


def _primeira_da_saida(sample):
    """A primeira decisão do sample, limpa como na fachada do raspador."""
    return _tabela_normalizada(tabela_de_decisoes(parse_decisoes([_resposta(sample)]))).iloc[0]


def test_campos_de_texto_corrido_saem_sem_cr_e_os_html_como_vieram():
    r"""``*_texto`` (também em lista) perde o ``\r``; ``*_html``, que tem o mesmo texto, fica como veio."""
    primeira = _primeira_da_saida("listar_decisoes/single_page.json")

    assert primeira["partes_lista_texto"] == (
        "RECLTE.(S)          : FLEURY S.A.\nADV.(A/S)           : Advogado Ficticio 1\n"
        "RECLDO.(A/S)        : TRIBUNAL SUPERIOR DO TRABALHO\nADV.(A/S)           : SEM REPRESENTAÇÃO NOS AUTOS\n"
        "INTDO.(A/S)         : MINISTÉRIO PÚBLICO DO TRABALHO\nPROC.(A/S)(ES)      : PROCURADOR-GERAL DA REPÚBLICA"
    )
    assert primeira["documental_publicacao_lista_texto"] == (
        "PROCESSO ELETRÔNICO\nDJe-039 DIVULG 21/02/2020 PUBLIC 26/02/2020"
    )
    assert primeira["documental_observacao_texto"] == "10/11/2020\t\t\t\nLegislação feita por:(JMP)."
    assert primeira["documental_observacao_html"] == "10/11/2020\t\t\t\r\nLegislação feita por:(JMP)."
    assert primeira["documental_legislacao_citada_texto"][:2] == [
        (
            "LEG-FED   DEL-005452       ANO-1943\n          ART-00003   \n"
            "          CLT-1943 CONSOLIDAÇÃO DAS LEIS DO TRABALHO\n"
        ),
        (
            "LEG-FED   LEI-013105       ANO-2015\n          ART-00988 ART-00989 INC-00002 \n"
            "          CPC-2015 CÓDIGO DE PROCESSO CIVIL\n"
        ),
    ]


def test_ata_do_acordao_sai_sem_cr():
    primeira = _primeira_da_saida("listar_decisoes/acordaos.json")

    assert primeira["acordao_ata"].startswith(
        "Após o voto do Ministro Ricardo Lewandowski (Relator), que negava provimento ao agravo regimental, pediu "
        "destaque o Ministro Nunes Marques. Segunda Turma, Sessão Virtual de 5.8.2022 a 15.8.2022.\n\n"
        "           Decisão: Em continuidade à Sessão Virtual"
    )


def test_contagem_comeca_pelo_total_sem_valor():
    linhas = parse_contagem(_resposta("contar_decisoes/results_normal.json"))

    assert linhas[:2] == [
        {"faceta": "total", "valor": None, "n": 3369},
        {"faceta": "processo_classe_processual_unificada_classe_sigla", "valor": "Rcl", "n": 3369},
    ]


@pytest.mark.parametrize(
    "caminhos",
    [[("timed_out",)], [("_shards",)], [("timed_out",), ("_shards",)], [("_shards", "failed")]],
    ids=["sem_timed_out", "sem_shards", "sem_os_dois", "shards_sem_failed"],
)
def test_resposta_sem_os_campos_de_completude_nao_e_recusada(caminhos):
    """Sem ``timed_out``, sem ``_shards`` ou sem a contagem de falhas, a resposta vale como completa."""
    resposta = _resposta("listar_decisoes/single_page.json")
    for *pais, chave in caminhos:
        alvo = resposta["result"]
        for pai in pais:
            alvo = alvo[pai]
        del alvo[chave]

    validate_search_response(resposta)
