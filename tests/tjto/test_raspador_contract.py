"""O que a busca do TJTO envia e repassa: o corpo do POST, a pausa, a pasta de ``retomada``, o perfil e os erros.

O ``_add_post`` de ``_cjsg_contract.py`` casa o corpo montado pelo próprio
``build_cjsg_payload``, e por isso não confere o corpo; aqui ele é comparado com
os valores literais. As respostas são os samples reais.
"""

import json
from urllib.parse import parse_qsl

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjto.download import BASE_URL, EMENTA_URL
from tests._helpers import corpo_enviado, load_sample, timeout_enviado

SLEEP_TIME = 0.25

# O corpo da página 1 sem filtros: datas, número e ``tempo_julgados`` vazios, e sem ``soementa``.
CORPO_SEM_FILTROS = {
    "start": "0",
    "rows": "20",
    "type_minuta_selected": "1",
    "q": "dano moral",
    "tip_criterio_inst": "2",
    "tip_criterio_data": "DESC",
    "numero_processo": "",
    "tempo_julgados": "",
    "dat_jul_ini": "",
    "dat_jul_fim": "",
}


def _corpos() -> list[dict[str, str]]:
    return [dict(parse_qsl(corpo_enviado(call.request), keep_blank_values=True)) for call in responses.calls]


def _servir(*samples: str) -> None:
    for sample in samples:
        responses.add(
            responses.POST, BASE_URL, body=load_sample("tjto", sample), content_type="text/html; charset=utf-8"
        )


@pytest.fixture
def sem_pausa(mocker):
    mocker.patch("time.sleep")


@responses.activate
@pytest.mark.usefixtures("sem_pausa")
def test_cjsg_sem_filtros_envia_os_campos_vazios():
    _servir("cjsg/single_page.html")

    jus.scraper("tjto").cjsg("dano moral", paginas=1)

    assert _corpos() == [CORPO_SEM_FILTROS]


@responses.activate(registry=OrderedRegistry)
@pytest.mark.usefixtures("sem_pausa")
def test_cjpg_com_datas_pede_o_intervalo_personalizado():
    """Com as datas, ``tempo_julgados="pers"``, sem o qual o portal as ignora; a página 2 vai com ``start=20``."""
    _servir("cjpg/results_normal_page_01.html", "cjpg/results_normal_page_02.html")

    jus.scraper("tjto").cjpg(
        "dano moral", paginas=range(1, 3), data_julgamento_inicio="01/03/2024", data_julgamento_fim="31/03/2024"
    )

    pedido = {
        **CORPO_SEM_FILTROS, "tip_criterio_inst": "1", "tempo_julgados": "pers",
        "dat_jul_ini": "01/03/2024", "dat_jul_fim": "31/03/2024",
    }
    assert _corpos() == [pedido, {**pedido, "start": "20"}]


@responses.activate
@pytest.mark.usefixtures("sem_pausa")
def test_cjpg_com_todos_os_filtros():
    _servir("cjpg/sentencas_page_01.html")

    jus.scraper("tjto").cjpg(
        "dano moral",
        paginas=1,
        tipo_documento="sentencas",
        ordenacao="ASC",
        numero_processo="0002320-71.2025.8.27.2733",
        data_julgamento_inicio="01/01/2026",
        data_julgamento_fim="31/12/2026",
        soementa=True,
    )

    assert _corpos() == [{
        **CORPO_SEM_FILTROS,
        "type_minuta_selected": "3",
        "tip_criterio_inst": "1",
        "tip_criterio_data": "ASC",
        "numero_processo": "0002320-71.2025.8.27.2733",
        "tempo_julgados": "pers",
        "dat_jul_ini": "01/01/2026",
        "dat_jul_fim": "31/12/2026",
        "soementa": "on",
    }]


@pytest.mark.parametrize(("metodo", "pasta"), [("cjsg", "cjsg"), ("cjpg", "cjpg")])
@responses.activate(registry=OrderedRegistry)
def test_sleep_time_do_construtor_e_a_pausa_entre_as_paginas(pausas, metodo, pasta):
    _servir(f"{pasta}/results_normal_page_01.html", f"{pasta}/results_normal_page_02.html")

    getattr(jus.scraper("tjto", sleep_time=SLEEP_TIME), metodo)("dano moral", paginas=range(1, 3))

    assert pausas == [SLEEP_TIME]


@pytest.mark.parametrize("metodo", ["cjsg", "cjpg"])
@responses.activate(registry=OrderedRegistry)
@pytest.mark.usefixtures("sem_pausa")
def test_retomada_grava_a_pasta_que_o_parse_le(tmp_path, metodo):
    """A pasta de ``<metodo>_download(retomada=...)`` dá ao ``<metodo>_parse`` a tabela da lista de páginas."""
    brutos = [load_sample("tjto", f"{metodo}/results_normal_page_0{pagina}.html") for pagina in (1, 2)]
    _servir(f"{metodo}/results_normal_page_01.html", f"{metodo}/results_normal_page_02.html")
    tjto = jus.scraper("tjto")
    parse = getattr(tjto, f"{metodo}_parse")

    pasta = getattr(tjto, f"{metodo}_download")("dano moral", paginas=range(1, 3), retomada=tmp_path / "r")

    assert pasta == str(tmp_path / "r")
    pd.testing.assert_frame_equal(parse(pasta), parse(brutos))
    assert len(parse(pasta)) == 40


@responses.activate
@pytest.mark.usefixtures("sem_pausa")
def test_cjpg_repassa_a_retomada_ao_download(tmp_path):
    _servir("cjpg/single_page.html")

    tabela = jus.scraper("tjto").cjpg("despejo", paginas=1, retomada=tmp_path / "r")

    assert (tmp_path / "r" / "retomada.sqlite").is_file()
    assert len(tabela) == 10


@responses.activate
@pytest.mark.usefixtures("sem_pausa")
def test_cjpg_download_sem_filtros_pede_o_primeiro_grau_sem_soementa():
    _servir("cjpg/single_page.html")

    jus.scraper("tjto").cjpg_download("despejo", paginas=1)

    assert _corpos() == [{**CORPO_SEM_FILTROS, "q": "despejo", "tip_criterio_inst": "1"}]


def test_cjpg_download_confere_a_pesquisa_e_diz_o_metodo_no_filtro_desconhecido():
    tjto = jus.scraper("tjto")

    with pytest.raises(TypeError, match="É necessário fornecer o parâmetro 'pesquisa'"):
        tjto.cjpg_download(None)
    with pytest.raises(TypeError, match=r"^TJTOScraper\.cjpg_download\(\) got unexpected keyword"):
        tjto.cjpg_download("dano moral", filtro_inexistente=1)


@responses.activate
@pytest.mark.usefixtures("sem_pausa")
def test_politica_do_perfil_cjsg_chega_a_busca():
    """O POST da busca usa o perfil ``"cjsg"``: o ``timeout`` ajustado nele chega ao pedido."""
    _servir("cjsg/single_page.html")

    jus.scraper("tjto", politica={"cjsg": {"timeout": 91}}).cjsg("dano moral", paginas=1)

    assert timeout_enviado(responses.calls[0].request) == 91


@responses.activate
@pytest.mark.usefixtures("sem_pausa")
def test_pagina_que_nao_e_a_lista_traz_a_url_da_busca():
    responses.add(responses.POST, BASE_URL, body="<html><body><h1>Manutenção</h1></body></html>")

    with pytest.raises(PaginaInesperadaError) as erro:
        jus.scraper("tjto").cjsg("dano moral", paginas=1)

    assert erro.value.url == BASE_URL


@responses.activate
def test_bloqueio_do_waf_identifica_o_tribunal_a_url_e_o_bloqueador():
    responses.add(responses.POST, BASE_URL, body="", status=202, headers={"x-amzn-waf-action": "challenge"})

    with pytest.raises(BotChallengeBlockedError) as erro:
        jus.scraper("tjto").cjsg("dano moral", paginas=1)

    assert (erro.value.tribunal, erro.value.url, erro.value.bot_manager) == ("TJTO", BASE_URL, "AWS WAF")
    assert str(erro.value) == (
        f"O AWS WAF do TJTO bloqueou a requisição a {BASE_URL} (desafio ou CAPTCHA), o que acontece depois de "
        "algumas buscas seguidas do mesmo IP e o raspador não resolve. Aguarde pelo menos 10 minutos antes de "
        "tentar de novo."
    )


@responses.activate(registry=OrderedRegistry)
@pytest.mark.usefixtures("sem_pausa")
def test_bloqueio_no_meio_da_paginacao_diz_o_que_falta_e_quando_pedir_de_novo():
    _servir("cjsg/results_normal_page_01.html", "cjsg/results_normal_page_02.html")
    responses.add(responses.POST, BASE_URL, body="", status=202, headers={"x-amzn-waf-action": "challenge"})

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tjto").cjsg("dano moral", paginas=range(1, 5))

    assert str(erro.value) == (
        f"TJTO: a página 3 falhou (BotChallengeBlockedError({str(erro.value.__cause__)!r})), e a busca parou. "
        "As 2 página(s) baixadas antes estão, já lidas, no atributo .resultado do erro; faltam as páginas [3, 4], "
        "que podem ser pedidas de novo com paginas=. Peça-as de novo depois de pelo menos 10 minutos, quando o "
        "bloqueio do AWS WAF passa."
    )


@responses.activate
def test_ementa_que_o_solr_nao_acha_vem_vazia():
    """A resposta real da ementa com ``docs`` vazio, como o Solr responde ao ``id`` que não acha: ``{}``."""
    resposta = json.loads(load_sample("tjto", "cjsg/ementa_f4b3440350bb6c8e6bdd708d78c43e85.json"))
    resposta["response"].update(numFound=0, docs=[])
    responses.add(responses.GET, EMENTA_URL, json=resposta)

    assert jus.scraper("tjto").cjsg_ementa("00000000000000000000000000000000") == {}
