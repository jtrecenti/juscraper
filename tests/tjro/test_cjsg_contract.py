"""Offline contract tests for TJRO cjsg.

TJRO paginates via ``from`` offset: ``paginas=1`` sends ``from=0``,
``paginas=2`` sends ``from=10``. The contract confirms both the DataFrame
schema and the offset-based wire payload, page-by-page.
"""
import json

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, DesafioF5Error
from juscraper.courts.tjro.download import BASE_URL
from tests._helpers import corpo_json_enviado, load_sample, load_sample_bytes
from tests.tjro._cjsg_contract import _add_page


def test_cjsg_parse_traz_a_chave_do_documento_sem_deduplicar():
    """``id_documento`` é o ``_id`` de cada hit, na ordem do portal, na última coluna."""
    brutos = [json.loads(load_sample("tjro", f"cjsg/results_normal_page_0{n}.json")) for n in (1, 2)]
    ids = [hit["_id"] for bruto in brutos for hit in bruto["hits"]["hits"]]

    df = jus.scraper("tjro").cjsg_parse(brutos)

    assert df.columns[-1] == "id_documento"
    assert df["id_documento"].tolist() == ids
    assert df["id_documento"].is_unique
    assert len(df) == len(ids)


@responses.activate
def test_cjsg_filtro_padrao_vai_em_tipo_raw(mocker):
    """A página 1 sai com ``from=0`` e o filtro padrão em ``tipo.raw``."""
    mocker.patch("time.sleep")
    _add_page("mandado de seguranca", 1, "cjsg/single_page.json")

    jus.scraper("tjro").cjsg("mandado de seguranca", paginas=1)

    # O matcher deriva o esperado de ``build_cjsg_payload``; a chave do filtro
    # se confere no corpo enviado, para não depender do próprio builder.
    campos = corpo_json_enviado(responses.calls[0].request)["fields"]
    assert campos["tipo.raw"] == ["EMENTA"]
    assert "tipo" not in campos


@responses.activate
def test_cjsg_corpo_da_pagina_2(mocker):
    """O corpo inteiro da página 2, sem filtro: ``from=10``, a ordem, o ``token`` vazio e o destaque da ementa.

    Confere o corpo literal, e não o de ``build_cjsg_payload``, que o matcher de ``_add_page`` usa.
    """
    mocker.patch("time.sleep")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.json")

    jus.scraper("tjro").cjsg("dano moral", paginas=[2])

    assert corpo_json_enviado(responses.calls[0].request) == {
        "from": 10,
        "size": 10,
        "fields": {"tipo.raw": ["EMENTA"], "query": "dano moral"},
        "sort": [{"_score": "desc"}, {"dtjulgamento": "desc"}],
        "token": "",
        "highlight": {
            "type": "plain",
            "number_of_fragments": 1,
            "fragment_size": 3000,
            "require_field_match": "true",
            "pre_tags": ["<em>"],
            "post_tags": ["</em>"],
            "fields": [{"ds_modelo_documento": {"number_of_fragments": 1}}],
        },
    }


@responses.activate
def test_cjsg_pausa_o_sleep_time_entre_as_paginas(pausas):
    """Uma pausa, do ``sleep_time`` do construtor, entre as duas páginas: o firewall bloqueia pedidos seguidos."""
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.json")

    jus.scraper("tjro", sleep_time=0.25).cjsg("dano moral", paginas=range(1, 3))

    assert pausas == [0.25]


@responses.activate
def test_retomada_grava_as_paginas_e_a_segunda_chamada_nao_pede_de_novo(mocker, tmp_path):
    """Com ``retomada=``, as páginas ficam na pasta: a mesma busca depois lê dela, sem pedir ao firewall."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.json")
    tjro = jus.scraper("tjro")
    sem_retomada = tjro.cjsg("dano moral", paginas=range(1, 3))
    responses.calls.reset()

    primeira = tjro.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path)
    assert len(responses.calls) == 2
    segunda = tjro.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path)

    assert len(responses.calls) == 2
    pd.testing.assert_frame_equal(primeira, sem_retomada)
    pd.testing.assert_frame_equal(segunda, sem_retomada)


@responses.activate
def test_cjsg_manda_os_cabecalhos_da_pagina_do_juris(mocker):
    """Cada página sai com User-Agent de navegador e ``Referer``, sem perder a identificação do juscraper.

    Sem User-Agent de navegador, o firewall serve "Página Bloqueada"; sem
    ``Referer``, o desafio em JavaScript (16/12/2026).
    """
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.json")

    jus.scraper("tjro").cjsg("dano moral", paginas=range(1, 3))

    assert len(responses.calls) == 2
    for chamada in responses.calls:
        cabecalhos = chamada.request.headers
        assert cabecalhos["User-Agent"].startswith("Mozilla/5.0 (")
        assert "juscraper/" in cabecalhos["User-Agent"]
        assert cabecalhos["Referer"] == "https://juris.tjro.jus.br/"
        assert cabecalhos["Origin"] == "https://juris.tjro.jus.br"


@responses.activate
def test_pagina_de_bloqueio_falha_na_primeira_resposta(mocker):
    """A página "Página Bloqueada" do WAF (HTTP 200, ``text/html``) levanta sem nova tentativa.

    O perfil ``cjsg`` exige JSON e repetia o pedido 3 vezes, com espera,
    antes de ``InvalidJSONResponseError``: 6 pedidos contra o WAF por busca.
    """
    sleep = mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample_bytes("tjro", "cjsg/bloqueio_robotizacao.html"),
        content_type="text/html",
    )

    with pytest.raises(BotChallengeBlockedError) as erro:
        jus.scraper("tjro").cjsg("dano moral", paginas=1)

    assert len(responses.calls) == 1
    sleep.assert_not_called()
    assert (erro.value.tribunal, erro.value.url, erro.value.reference, erro.value.bot_manager) == (
        "TJRO",
        BASE_URL,
        "11638845538757734999",
        "WAF",
    )
    assert str(erro.value) == (
        f'O portal do TJRO bloqueou a requisição em {BASE_URL} (página "Página Bloqueada", com HTTP 200): '
        '"Seu acesso a esta página foi bloqueado por suspeita de robotização. Por favor, abra um chamado através do '
        "e-mail suporte@tjro.jus.br, informando 'Acesso Bloqueado' no assunto e os dados informados abaixo no corpo "
        'do e-mail.". Support ID: 11638845538757734999. O firewall do TJRO bloqueia o IP inteiro, por alguns '
        "minutos, depois de uma sequência de pedidos. Espere antes de repetir e use retomada= para continuar a "
        "coleta sem pedir de novo as páginas já baixadas."
    )


@responses.activate
def test_desafio_do_f5_falha_na_primeira_resposta(mocker):
    """O desafio em JavaScript do F5 (HTTP 200, ``text/html``) levanta ``DesafioF5Error`` sem nova tentativa.

    Antes, o perfil ``cjsg`` o tratava como corpo sem JSON, repetia o pedido ao
    firewall e terminava em ``InvalidJSONResponseError``, que o marker
    ``anti_bot`` não converte em xfail. O sample são os 3.000 primeiros
    caracteres do desafio de 16/12/2026 (ver o modo ``desafio`` de
    ``tests/fixtures/capture/tjro.py``).
    """
    sleep = mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample_bytes("tjro", "cjsg/desafio_f5.html"),
        content_type="text/html",
    )

    with pytest.raises(DesafioF5Error) as erro:
        jus.scraper("tjro").cjsg("dano moral", paginas=1)

    assert len(responses.calls) == 1
    sleep.assert_not_called()
    assert (erro.value.tribunal, erro.value.bot_manager) == ("TJRO", "F5")
    assert "CJSG_HEADERS" in str(erro.value)
    assert "espere alguns minutos" in str(erro.value)
