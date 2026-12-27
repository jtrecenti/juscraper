"""Linhas inteiras do ``cjsg_parse`` do TJBA nos samples reais, a chave da decisão sem ``hash`` e o corpo da busca."""
import json
from datetime import date
from typing import Any

import pytest
import responses

import juscraper as jus
from juscraper.courts.tjba.download import _chave_da_decisao
from juscraper.courts.tjba.exceptions import DecisoesRepetidasWarning
from tests._helpers import load_sample
from tests.tjba._cjsg_contract import TAMANHO_DOS_SAMPLES, _add_page


def _pagina(nome: str) -> dict[str, Any]:
    pagina: dict[str, Any] = json.loads(load_sample("tjba", f"cjsg/{nome}.json"))
    return pagina


def test_cjsg_parse_traz_cada_campo_da_decisao_no_sample():
    """A primeira e a última decisão da página 1 real, campo a campo, na ordem das colunas."""
    df = jus.scraper("tjba").cjsg_parse([_pagina("results_normal_page_01")])

    assert list(df.columns) == [
        "processo", "relator", "orgao_julgador", "instancia", "classe", "tipo_decisao",
        "data_publicacao", "ementa", "hash", "relator_id", "orgao_julgador_id", "classe_id",
        "inteiro_teor", "tipo_decisao_portal",
    ]
    assert len(df) == 10
    primeira, ultima = df.iloc[0].to_dict(), df.iloc[-1].to_dict()
    ementa_da_primeira, ementa_da_ultima = primeira.pop("ementa"), ultima.pop("ementa")
    assert primeira == {
        "processo": "8000948-61.2020.8.05.0041",
        "relator": "ALBERTO RAIMUNDO GOMES DOS SANTOS",
        "orgao_julgador": "TERCEIRA CAMARA CÍVEL",
        "instancia": "segundo_grau",
        "classe": "Apelação",
        "tipo_decisao": "acordao",
        "tipo_decisao_portal": "ACORDAO",
        "data_publicacao": date(2025, 12, 30),
        "hash": "99a2592c-871d-3616-94b9-06726f04a507",
        "relator_id": "137",
        "orgao_julgador_id": "9",
        "classe_id": "198",
        "inteiro_teor": None,
    }
    assert ementa_da_primeira.startswith("PODER JUDICIÁRIO TRIBUNAL  DE JUSTIÇA DO ESTADO DA BAHIA")
    assert len(ementa_da_primeira) == 3538
    assert ultima == {
        "processo": "0003539-48.2025.8.05.0271",
        "relator": "IVANA CARVALHO SILVA FERNANDES",
        "orgao_julgador": "TERCEIRA TURMA RECURSAL",
        "instancia": "turma_recursal",
        "classe": "Recurso Inominado",
        "tipo_decisao": "acordao",
        "tipo_decisao_portal": "ACORDAO",
        "data_publicacao": date(2025, 12, 29),
        "hash": "f462155f-7bf9-393b-a675-4b143cd1a7c4",
        "relator_id": "76",
        "orgao_julgador_id": "4",
        "classe_id": "460",
        "inteiro_teor": None,
    }
    assert ementa_da_ultima.endswith("pelo sistema. Ivana Carvalho Silva Fernandes Juíza Relatora")


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("relator", {"id": "76", "nome": "IVANA CARVALHO SILVA FERNANDES"}),
        ("classe", {"id": "460", "descricao": "Recurso Inominado"}),
        ("tipoDecisao", "DECISAO_MONOCRATICA"),
        ("ementa", "Outra ementa"),
        ("conteudo", "<p>Outro voto</p>"),
    ],
)
def test_chave_da_decisao_sem_hash_distingue_cada_campo_do_fim(campo, valor):
    """Duas decisões sem ``hash`` do mesmo processo, dia e órgão que só diferem em ``campo`` têm chaves distintas."""
    decisao = {**_pagina("results_normal_page_01")["data"]["filter"]["decisoes"][0], "hash": None}
    outra = {**decisao, campo: valor}

    assert _chave_da_decisao(decisao) != _chave_da_decisao(outra)


def test_cjsg_parse_conta_as_decisoes_repetidas_no_aviso():
    """Duas decisões da página 1 que voltam na página 2: o aviso diz quantas."""
    primeira, segunda = _pagina("results_normal_page_01"), _pagina("results_normal_page_02")
    decisoes = primeira["data"]["filter"]["decisoes"]
    segunda["data"]["filter"]["decisoes"][:2] = decisoes[-2:]

    with pytest.warns(DecisoesRepetidasWarning, match="TJBA: 2 decisões vieram repetidas"):
        df = jus.scraper("tjba").cjsg_parse([primeira, segunda])

    assert len(df) == 20


@responses.activate
def test_busca_sem_termo_vai_com_assunto_vazio(mocker):
    """Sem ``pesquisa``, o ``assunto`` vai vazio, com o número do recurso."""
    mocker.patch("time.sleep")
    numero = "8000948-61.2020.8.05.0041"
    _add_page("", 0, "cjsg/single_page.json", numero_recurso=numero, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    brutos = jus.scraper("tjba").cjsg_download(
        "", paginas=1, numero_recurso=numero, tamanho_pagina=TAMANHO_DOS_SAMPLES
    )

    assert len(brutos) == 1
