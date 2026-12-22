"""O que o raspador do TJMT repassa à busca: ``sleep_time``, a pasta de ``retomada``, o teto e a sigla.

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

SLEEP_TIME = 0.25


def _duas_paginas() -> None:
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    _add_page("dano moral", 2, "cjsg/single_page.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)


def test_sleep_time_padrao_e_um_segundo():
    assert TJMTScraper().sleep_time == 1.0


@responses.activate(registry=OrderedRegistry)
def test_sleep_time_do_construtor_e_a_pausa_entre_as_paginas(pausas):
    """Uma pausa, antes da página 2, do ``sleep_time`` dado, e não do default de 1 s."""
    _duas_paginas()

    jus.scraper("tjmt", sleep_time=SLEEP_TIME).cjsg("dano moral", paginas=range(1, 3), tamanho_pagina=1)

    assert pausas == [SLEEP_TIME]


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


def test_cpopg_e_cposg_dizem_a_sigla_do_tribunal():
    for metodo in ("cpopg", "cposg"):
        with pytest.raises(NotImplementedError, match=r"não implementada para TJMT\.$"):
            getattr(TJMTScraper(), metodo)("0000000-00.2024.8.11.0001")


class _SemRede:
    def __call__(self, *_args, **_kwargs):
        raise AssertionError("não deveria haver requisição de rede")


def test_pagina_alem_do_teto_e_recusada_antes_da_requisicao(mocker):
    """A API entrega só os 10.000 primeiros: com 10 por página, a página 1.001 é recusada antes do pedido."""
    scraper = TJMTScraper()
    mocker.patch.object(scraper, "_request_with_retry", side_effect=_SemRede())

    with pytest.raises(ValueError, match="foi pedida a página 1001"):
        scraper.cjsg_download("dano moral", paginas=[1001])


@responses.activate
def test_resposta_sem_a_lista_diz_o_campo_que_falta():
    """``no_results.json`` com ``value.resultados`` trocado por texto: a mensagem diz que a lista falta."""
    pagina = json.loads(load_sample("tjmt", "cjsg/no_results.json"))
    pagina["value"]["resultados"] = "não é lista"
    responses.add(responses.GET, API_URL, json=pagina)

    with pytest.raises(TJMTResponseError, match=r"^Resposta da API do TJMT não contém value\.resultados válido\."):
        jus.scraper("tjmt").cjsg_download("dano moral", paginas=1)
