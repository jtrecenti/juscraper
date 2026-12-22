"""Offline contract tests for JusbrScraper.cpopg.

Fluxo real do ``cpopg`` (de ``aggregators/jusbr/client.py``):

1. Para cada CNJ no input:
   a. ``clean_cnj`` reduz a 20 digitos. Se vazio, fallback ``CNJ Invalido``
      (sem HTTP).
   b. ``GET /api/v2/processos/?numeroProcesso=<cnj_limpo>`` -> lista.
      Se HTTP 404 (CNJ inexistente) ou ``content`` vazio, fallback
      ``Nao encontrado na lista inicial``.
   c. Para cada item na lista, ``GET /api/v2/processos/<numeroProcesso>``
      -> detalhes; row e ``parse_process_details_response``.
2. ``processo`` (canonico do projeto) aparece em **toda** linha — happy
   path via ``parse_process_details_response``, fallbacks injetam
   manualmente (followup 2 da #141). ``processo_pesquisado`` continua
   presente em fallbacks como sinonimo historico (flui via
   ``extra='allow'`` no schema). A reordenacao ``[processo_pesquisado,
   ...resto]`` so dispara quando o fallback ocorre.

``cpopg`` aceita so ``id_cnj`` (str ou ``list[str]``): o CNJ formatado chega
a query string so com digitos, e a lista dispara um par (lista, detalhes) por
CNJ, na ordem.

Samples sao capturados via ``tests/fixtures/capture/jusbr.py`` (regra do
projeto: nunca sintetizar a mao).
"""
import json

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.aggregators.jusbr.download import USER_AGENT
from tests._helpers import assert_unknown_kwarg_raises, load_sample
from tests.jusbr._raspador import CNJ_1, CNJ_1_FORMATADO, CNJ_2, CNJ_2_FORMATADO, LIST_URL, raspador_autenticado


def _lista_e_detalhes(sample: str, cnj_digitos: str) -> None:
    """A lista ``cpopg/<sample>.json``, pedida so com os digitos do CNJ, e os detalhes do 1o item dela.

    O ``numeroProcesso`` dos detalhes vem do sample (em vez de hardcode), o que
    deixa o contrato robusto a mudancas no CNJ neutro adotado pelo capture script.
    """
    lista = load_sample("jusbr", f"cpopg/{sample}.json")
    responses.add(
        responses.GET,
        LIST_URL,
        body=lista,
        status=200,
        content_type="application/json",
        match=[query_param_matcher({"numeroProcesso": cnj_digitos})],
    )
    responses.add(
        responses.GET,
        f"{LIST_URL}{json.loads(lista)['content'][0]['numeroProcesso']}",
        body=load_sample("jusbr", f"cpopg/{sample}_details.json"),
        status=200,
        content_type="application/json",
    )


@responses.activate(registry=OrderedRegistry)
def test_cpopg_typical_single_processo(mocker):
    """Um CNJ formatado -> 1 lista (so com digitos, pelo matcher) + 1 detalhes -> DataFrame com colunas do parser."""
    mocker.patch("time.sleep")
    scraper = raspador_autenticado()
    _lista_e_detalhes("typical_single", CNJ_1)

    df = scraper.cpopg(CNJ_1_FORMATADO)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    # Happy path emite essas colunas (parse_process_details_response).
    assert {"processo", "numeroProcesso", "idCodexTribunal", "detalhes"} <= set(df.columns)
    # Sem fallback, processo_pesquisado nao aparece — primeira coluna e
    # ``processo`` (insertion order do dict do parser).
    assert df.columns[0] == "processo"
    assert df.iloc[0]["processo"] == CNJ_1
    # A PDPJ recusa User-Agent que não é de navegador, e o default do core é ``juscraper/<versão>``.
    assert {chamada.request.headers["User-Agent"] for chamada in responses.calls} == {USER_AGENT}


@responses.activate(registry=OrderedRegistry)
def test_cpopg_lista_de_cnjs(mocker):
    """``id_cnj`` como ``list[str]`` -> 2 listas + 2 detalhes em ordem."""
    mocker.patch("time.sleep")
    scraper = raspador_autenticado()
    _lista_e_detalhes("list_two_first", CNJ_1)
    _lista_e_detalhes("list_two_second", CNJ_2)

    df = scraper.cpopg([CNJ_1_FORMATADO, CNJ_2_FORMATADO])

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 2
    assert {"processo", "numeroProcesso", "detalhes"} <= set(df.columns)
    assert sorted(df["processo"].tolist()) == sorted([CNJ_1, CNJ_2])


@responses.activate(registry=OrderedRegistry)
def test_cpopg_no_results(mocker):
    """CNJ inexistente: a API responde 404 -> fallback com ``processo_pesquisado``."""
    mocker.patch("time.sleep")
    scraper = raspador_autenticado()

    responses.add(
        responses.GET,
        LIST_URL,
        json={"erro": "Processo não encontrado"},
        status=404,
        match=[query_param_matcher({"numeroProcesso": CNJ_1})],
    )

    df = scraper.cpopg(CNJ_1_FORMATADO)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    # Followup 2 da #141: ``processo`` (canonico) presente em fallbacks.
    assert {"processo", "processo_pesquisado", "status_consulta"} <= set(df.columns)
    # Fallback dispara a reordenacao -> primeira coluna e processo_pesquisado.
    assert df.columns[0] == "processo_pesquisado"
    assert df.iloc[0]["status_consulta"] == "Nao encontrado na lista inicial"
    assert df.iloc[0]["processo"] == CNJ_1
    assert df.iloc[0]["processo_pesquisado"] == CNJ_1


@responses.activate(registry=OrderedRegistry)
def test_cpopg_cnj_invalido_nao_dispara_http(mocker):
    """``clean_cnj("abcde")`` retorna ``""`` -> fallback sem HTTP."""
    mocker.patch("time.sleep")
    scraper = raspador_autenticado()

    df = scraper.cpopg("abcde")

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    assert df.iloc[0]["status_consulta"] == "CNJ Invalido"
    # Followup 2 da #141: ambas as colunas presentes em fallback.
    assert df.iloc[0]["processo"] == "abcde"
    assert df.iloc[0]["processo_pesquisado"] == "abcde"
    # Nenhum responses.add foi feito; o fato do scraper nao tentar HTTP
    # e a propria assertiva (responses.activate falharia em request nao mockado).


def test_cpopg_sem_auth_levanta_runtime_error():
    """Sem ``auth(token)`` previo, ``cpopg`` aborta antes de qualquer HTTP."""
    scraper = jus.scraper("jusbr")
    with pytest.raises(RuntimeError, match=r"[Aa]utentica"):
        scraper.cpopg(CNJ_1_FORMATADO)


def test_kwarg_desconhecido_e_rejeitado():
    """Kwarg desconhecido vira ``TypeError`` canonico via ``InputCPOPGJusBR``, com o nome do metodo no prefixo.

    A validacao precede a checagem de auth, por isso o teste nao chama ``auth()``.
    """
    assert_unknown_kwarg_raises(jus.scraper("jusbr").cpopg, "filtro_inexistente", CNJ_1_FORMATADO)
