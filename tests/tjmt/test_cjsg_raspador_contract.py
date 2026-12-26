"""O que o raspador do TJMT repassa à busca: a pasta de ``retomada`` e o teto, e a resposta sem a lista.

A pausa e a sigla ficam nos contratos comuns, ``tests/test_sleep_time_configuravel.py`` e
``tests/test_cjsg_raspador_base.py``.

Com os samples reais da busca, servidos pelo ``responses``.
"""

import json

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.courts.tjmt.client import TJMTScraper
from juscraper.courts.tjmt.download import TJMTResponseError
from tests._helpers import load_sample
from tests.tjmt._cjsg_contract import API_URL, TAMANHO_DOS_SAMPLES, _add_page


def _duas_paginas() -> None:
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    _add_page("dano moral", 2, "cjsg/single_page.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)


@responses.activate(registry=OrderedRegistry)
def test_retomada_grava_a_pasta_que_o_cjsg_parse_le(tmp_path, mocker):
    """A pasta de ``cjsg_download(retomada=...)`` dá ao ``cjsg_parse`` a mesma tabela que a lista."""
    mocker.patch("time.sleep")
    paginas = [load_sample("tjmt", "cjsg/results_normal_page_01.json"), load_sample("tjmt", "cjsg/single_page.json")]
    _duas_paginas()
    scraper = jus.scraper("tjmt")

    pasta = scraper.cjsg_download("dano moral", paginas=range(1, 3), tamanho_pagina=1, retomada=tmp_path / "r")

    assert pasta == str(tmp_path / "r")
    tabela = scraper.cjsg_parse(pasta)
    assert len(tabela) == 2
    pd.testing.assert_frame_equal(tabela, scraper.cjsg_parse([json.loads(p) for p in paginas]))


@responses.activate
def test_pasta_da_0_7_0_sai_com_os_valores_novos_de_instancia(tmp_path, mocker):
    """A pasta antiga guarda "Segunda" e "Recursal"; a coleta que continua nela não mistura os dois vocabulários."""
    _add_page("dano moral", 1, "cjsg/janela_publicacao.json", tamanho_pagina=20)
    tjmt = jus.scraper("tjmt")
    com_os_da_api = mocker.patch("juscraper.courts.tjmt.parse._instancia", side_effect=lambda da_api, _orgao: da_api)
    pasta = tjmt.cjsg_download("dano moral", paginas=1, tamanho_pagina=20, retomada=tmp_path)
    assert com_os_da_api.called
    mocker.stopall()

    tabela = tjmt.cjsg_parse(pasta)

    nova = tjmt.cjsg_parse([json.loads(load_sample("tjmt", "cjsg/janela_publicacao.json"))])
    pd.testing.assert_frame_equal(tabela, nova)
    assert "turma_recursal" in set(tabela["instancia"])


@responses.activate
def test_pagina_alem_do_teto_e_recusada_antes_da_requisicao():
    """A API entrega só os 10.000 primeiros: com 10 por página, a página 1.001 é recusada antes do pedido."""
    with pytest.raises(ValueError, match="foi pedida a página 1001"):
        TJMTScraper().cjsg_download("dano moral", paginas=[1001])
    assert len(responses.calls) == 0


@responses.activate
def test_resposta_sem_a_lista_diz_o_campo_que_falta():
    """``no_results.json`` com ``value.resultados`` trocado por texto: a mensagem diz que a lista falta."""
    pagina = json.loads(load_sample("tjmt", "cjsg/no_results.json"))
    pagina["value"]["resultados"] = "não é lista"
    responses.add(responses.GET, API_URL, json=pagina)

    with pytest.raises(TJMTResponseError, match=r"^Resposta da API do TJMT não contém value\.resultados válido\."):
        jus.scraper("tjmt").cjsg_download("dano moral", paginas=1)
