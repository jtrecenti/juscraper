"""O que o ``cjsg_download`` do TJRN manda ao portal e o que faz com a resposta, sobre os samples reais.

O portal responde pela página pedida no corpo (``page``); o mock serve o
sample de cada página. Os erros conferem o tribunal da
:class:`~juscraper.core.exceptions.PaginaInesperadaError` e o resultado da
:class:`~juscraper.core.exceptions.ColetaParcialError`.
"""
import json

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjrn.download import BASE_URL
from tests._helpers import corpo_json_enviado, load_sample

_PAGINAS = {1: "cjsg/results_normal_page_01.json", 2: "cjsg/results_normal_page_02.json"}


def _sample(pagina: int) -> dict:
    dados: dict = json.loads(load_sample("tjrn", _PAGINAS[pagina]))
    return dados


def _portal(trocar=None) -> None:
    """Serve a página do corpo; ``trocar(pagina, dados)`` muda a resposta antes de servir."""

    def responder(request):
        pagina = json.loads(request.body)["page"]
        dados = _sample(pagina)
        if trocar is not None:
            dados = trocar(pagina, dados)
        return (200, {"Content-Type": "application/json"}, json.dumps(dados))

    responses.add_callback(responses.POST, BASE_URL, callback=responder)


def _corpo(page: int) -> dict:
    return {
        "jurisprudencia": {
            "ementa": "dano moral",
            "inteiro_teor": "",
            "nr_processo": "",
            "id_classe_judicial": "",
            "id_orgao_julgador": "",
            "id_relator": "",
            "id_colegiado": "",
            "id_juiz": "",
            "id_vara": "",
            "dt_inicio": "",
            "dt_fim": "",
            "origem": "",
            "sistema": "",
            "decisoes": "",
            "jurisdicoes": "",
            "grau": "",
        },
        "page": page,
        "usuario": {"matricula": "", "token": ""},  # nosec
    }


@responses.activate
def test_busca_sem_filtros_manda_os_campos_vazios_e_a_pagina_de_cada_pedido(mocker):
    """O filtro ausente vai como ``""`` (os de nome, sem lista), e cada pedido leva a sua página."""
    mocker.patch("time.sleep")
    _portal()

    brutos = jus.scraper("tjrn").cjsg_download("dano moral", paginas=[1, 2])

    assert [corpo_json_enviado(chamada.request) for chamada in responses.calls] == [_corpo(1), _corpo(2)]
    assert brutos == [_sample(1), _sample(2)]


@responses.activate
def test_primeira_pagina_sem_contagem_levanta_com_o_tribunal(mocker):
    mocker.patch("time.sleep")

    def sem_total(_pagina, dados):
        del dados["hits"]["total"]
        return dados

    _portal(sem_total)

    with pytest.raises(PaginaInesperadaError) as erro:
        jus.scraper("tjrn").cjsg_download("dano moral", paginas=[1])
    assert erro.value.tribunal == "TJRN"


@responses.activate
def test_primeira_pagina_com_um_item_a_menos_levanta_com_o_tribunal(mocker):
    """A página 1 de uma busca de várias páginas com 9 decisões contradiz a contagem: o erro traz o tribunal."""
    mocker.patch("time.sleep")

    def um_a_menos(_pagina, dados):
        dados["hits"]["hits"].pop()
        return dados

    _portal(um_a_menos)

    with pytest.raises(PaginaInesperadaError) as erro:
        jus.scraper("tjrn").cjsg_download("dano moral", paginas=[1])
    assert erro.value.tribunal == "TJRN"


@responses.activate
def test_falha_na_segunda_pagina_devolve_a_primeira_lida(mocker):
    """A coleta parcial traz a tabela da página 1, lida pelo parser do TJRN."""
    mocker.patch("time.sleep")

    def segunda_sem_lista(pagina, dados):
        if pagina == 2:
            del dados["hits"]["hits"]
        return dados

    _portal(segunda_sem_lista)

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tjrn").cjsg("dano moral", paginas=[1, 2])

    resultado = erro.value.resultado
    assert resultado["processo"].tolist() == jus.scraper("tjrn").cjsg_parse([_sample(1)])["processo"].tolist()
    assert resultado["processo"].iloc[0] == "0816519-65.2025.8.20.5124"
    assert len(resultado) == 10


@responses.activate
def test_retomada_grava_as_paginas_na_pasta_e_nao_pede_de_novo(mocker, tmp_path):
    mocker.patch("time.sleep")
    _portal()
    tjrn = jus.scraper("tjrn")
    sem_retomada = tjrn.cjsg("dano moral", paginas=[1, 2])
    responses.calls.reset()

    com_retomada = tjrn.cjsg("dano moral", paginas=[1, 2], retomada=tmp_path)
    assert len(responses.calls) == 2
    responses.calls.reset()
    de_novo = tjrn.cjsg("dano moral", paginas=[1, 2], retomada=tmp_path)

    assert len(responses.calls) == 0
    assert len(sem_retomada) == 20
    pd.testing.assert_frame_equal(com_retomada, sem_retomada)
    pd.testing.assert_frame_equal(de_novo, sem_retomada)
