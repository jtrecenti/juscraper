"""O que o ``cjsg`` do TJPI pede ao portal e o que faz com a resposta: perfil, codificação, pausa e retomada."""
import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjpi.download import BASE_URL, build_cjsg_params
from juscraper.courts.tjpi.schemas import InputCJSGTJPI
from tests._helpers import load_sample_bytes, timeout_enviado
from tests.tjpi._cjsg_contract import _add_page

SLEEP_TIME = 0.25
SEM_RESULTADO = "juscraper_probe_zero_hits_xyzqwe"


@responses.activate
def test_busca_vai_com_o_timeout_do_perfil_cjsg(mocker):
    """O GET sai pelo perfil ``cjsg`` (30 s), e não pelo default do core (60 s)."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")

    jus.scraper("tjpi").cjsg_download("dano moral", paginas=1)

    assert [timeout_enviado(chamada.request) for chamada in responses.calls] == [30]


@responses.activate
def test_html_sem_charset_no_cabecalho_e_lido_como_utf8(mocker):
    """Sem ``charset`` no ``Content-Type``, o ``requests`` leria o HTML em latin-1; o download o lê em UTF-8."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample_bytes("tjpi", "cjsg/single_page.html"),
        status=200,
        content_type="text/html",
        match=[query_param_matcher(build_cjsg_params(InputCJSGTJPI(pesquisa="usucapiao"), page=1))],
    )

    df = jus.scraper("tjpi").cjsg("usucapiao", paginas=1)

    assert df["tipo"].tolist() == ["Decisão Terminativa de 2º Grau"] * 5
    assert df["classe"].iloc[4] == "MANDADO DE SEGURANÇA CÍVEL"


@pytest.mark.parametrize("paginas", [None, 1])
@responses.activate
def test_busca_vazia_a_partir_da_pagina_1_pede_uma_pagina_so(mocker, paginas):
    """A página 1 com o aviso de busca vazia já dá o total: ela não é pedida de novo."""
    mocker.patch("time.sleep")
    _add_page(SEM_RESULTADO, 1, "cjsg/no_results.html")

    df = jus.scraper("tjpi").cjsg(SEM_RESULTADO, paginas=paginas)

    assert df.empty
    assert len(responses.calls) == 1


@responses.activate
def test_pagina_1_pedida_so_para_o_total_espera_o_sleep_time(pausas):
    """Na página além do total, a página 1 pedida para ler o total espera o ``sleep_time`` depois da primeira."""
    _add_page("dano moral", 10**6, "cjsg/alem_do_total.html")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")

    jus.scraper("tjpi", sleep_time=SLEEP_TIME).cjsg_download("dano moral", paginas=[10**6])

    assert len(responses.calls) == 2
    assert pausas == [SLEEP_TIME]


@responses.activate
def test_falha_na_pagina_2_devolve_a_pagina_1_lida(mocker):
    """A coleta parcial traz, já em tabela, as linhas da página baixada antes da falha."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    _add_page("dano moral", 2, "cjsg/alem_do_total.html")

    with pytest.raises(ColetaParcialError, match="TJPI: a página 2 falhou") as erro:
        jus.scraper("tjpi").cjsg("dano moral", paginas=[1, 2])

    resultado = erro.value.resultado
    assert resultado.shape == (25, 8)
    assert resultado["processo"].iloc[0] == "0800002-98.2022.8.18.0062"


@responses.activate
def test_retomada_grava_as_paginas_e_a_segunda_leitura_nao_pede_nada(mocker, tmp_path):
    """Com ``retomada``, as páginas vão para a pasta; a mesma busca de novo lê a pasta, sem requisição."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.html")
    tjpi = jus.scraper("tjpi")
    sem_retomada = tjpi.cjsg("dano moral", paginas=range(1, 3))
    responses.calls.reset()

    primeira = tjpi.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path)
    assert len(responses.calls) == 2
    responses.calls.reset()
    segunda = tjpi.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path)

    assert len(responses.calls) == 0
    assert len(sem_retomada) == 50
    pd.testing.assert_frame_equal(primeira, sem_retomada)
    pd.testing.assert_frame_equal(segunda, sem_retomada)
