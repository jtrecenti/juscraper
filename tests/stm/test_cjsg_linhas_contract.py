"""Linhas inteiras do ``cjsg_parse`` do STM e o erro do bloqueio do WAF, com os samples reais."""
from __future__ import annotations

import datetime

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.courts.stm.download import BASE_URL
from tests._helpers import load_sample, trocar


def _linhas(sample: str) -> list[dict[str, object]]:
    df = jus.scraper("stm").cjsg_parse([load_sample("stm", f"cjsg/{sample}")])
    return [
        {str(coluna): None if valor is pd.NaT else valor for coluna, valor in linha.items()}
        for linha in df.to_dict("records")
    ]


def test_documento_sai_com_a_linha_inteira():
    [linha] = _linhas("single_page.html")

    assert str(linha.pop("ementa")).startswith("RECURSO DEFENSIVO. APELAÇÃO. FURTO SIMPLES.")
    assert linha == {
        "processo": "0000088-44.2014.7.07.0007",
        "classe": "APELAÇÃO",
        "relator": "MARIA ELIZABETH GUIMARÃES TEIXEIRA ROCHA",
        "relator_acordao": None,
        "revisor": "LUIS CARLOS GOMES MATTOS",
        "assunto": "1) DIREITO PENAL MILITAR,CRIMES CONTRA O PATRIMÔNIO,FURTO,FURTO .",
        "data_autuacao": datetime.date(2015, 3, 23),
        "data_julgamento": datetime.date(2015, 11, 10),
        "data_publicacao": datetime.date(2015, 12, 10),
        "url_inteiro_teor": "https://www2.stm.jus.br/pesquisa/acordao/2015/50/10022722/10022722.pdf",
        "id_documento": "fde435a51e657229ddd7f670b2a704e3",
        "modais": ["referencia_legislativa", "notas", "thesaurus"],
    }


def test_documento_sem_ementa_nem_revisor_e_com_um_modal():
    """O documento antigo sem ementa, revisor nem data de publicação sai com essas células vazias."""
    assert _linhas("modais_so_indexacao.html") == [
        {
            "processo": "0000151-51.2015.7.00.0000",
            "classe": "INQUÉRITO POLICIAL MILITAR",
            "relator": "MARIA ELIZABETH GUIMARÃES TEIXEIRA ROCHA",
            "relator_acordao": None,
            "revisor": None,
            "assunto": "1) DIREITO PENAL MILITAR,PARTE GERAL ,TIPICIDADE.  2) DIREITO PROCESSUAL PENAL MILITAR,AÇÃO "
            "PENAL MILITAR.",
            "data_autuacao": datetime.date(2015, 7, 14),
            "data_julgamento": datetime.date(2015, 8, 3),
            "data_publicacao": None,
            "ementa": None,
            "url_inteiro_teor": "https://www2.stm.jus.br/pesquisa/acordao/2015/195/10000477/10000477.pdf",
            "id_documento": "042caa878301c6782b79e5629e9cc1bd",
            "modais": ["thesaurus"],
        }
    ]


@responses.activate
def test_bloqueio_do_waf_no_download_diz_o_endereco_e_o_bloqueador():
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("stm", "cjsg/waf_rejected.html"),
        content_type="text/html; charset=utf-8",
    )

    with pytest.raises(BotChallengeBlockedError) as erro:
        jus.scraper("stm").cjsg("deserção")

    url = responses.calls[0].request.url
    assert (erro.value.tribunal, erro.value.url, erro.value.bot_manager) == ("STM", url, "WAF")
    assert str(erro.value) == (
        f"O WAF do STM recusou a requisição em {url} (página 'Request Rejected', com HTTP 200). "
        "O bloqueio depende do IP de origem; tente de outra conexão, como uma residencial no Brasil."
    )


def test_bloqueio_do_waf_lido_da_pagina_salva_nao_tem_endereco():
    with pytest.raises(BotChallengeBlockedError) as erro:
        jus.scraper("stm").cjsg_parse([load_sample("stm", "cjsg/waf_rejected.html")])

    assert (erro.value.tribunal, erro.value.url, erro.value.bot_manager) == ("STM", "", "WAF")
    assert str(erro.value).startswith("O WAF do STM recusou a requisição (página 'Request Rejected'")
    assert str(erro.value).endswith("tente de outra conexão, como uma residencial no Brasil.")


def test_bloqueio_do_waf_sem_o_support_id_sai_sem_referencia():
    html = trocar(load_sample("stm", "cjsg/waf_rejected.html"), "Your support ID is: 14748640621862346384", "")

    with pytest.raises(BotChallengeBlockedError) as erro:
        jus.scraper("stm").cjsg_parse([html])

    assert erro.value.reference is None
