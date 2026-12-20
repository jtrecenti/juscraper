"""Offline contract tests for JusbrScraper.cpopg.

Fluxo real do ``cpopg`` (de ``aggregators/jusbr/client.py``):

1. Para cada CNJ no input:
   a. O número inválido sai na linha ``motivo_falha="entrada_invalida"``,
      sem HTTP; o válido vai sem a máscara (``clean_cnj``).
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

import jwt
import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.aggregators.jusbr.download import USER_AGENT
from tests._helpers import assert_unknown_kwarg_raises, load_sample

LIST_URL = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/"
DETAILS_URL_PREFIX = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/"
HMAC_KEY = "0123456789abcdef0123456789abcdef-test"

# Constantes neutras coordenadas com o capture script. Quando o capture script
# sanitiza um CNJ real, substitui por estes valores; os testes batem nos mesmos.
NEUTRAL_CNJ_1 = "0000000-00.0000.0.00.0000"
NEUTRAL_CNJ_1_DIGITS = "00000000000000000000"
NEUTRAL_CNJ_2 = "1111111-11.1111.1.11.1111"
NEUTRAL_CNJ_2_DIGITS = "11111111111111111111"


def _fake_jwt() -> str:
    encoded: str = jwt.encode({"sub": "tester", "exp": 9999999999}, HMAC_KEY, algorithm="HS256")
    return encoded


def _authenticated_scraper(sleep_time: float = 0.0):
    scraper = jus.scraper("jusbr", sleep_time=sleep_time)
    scraper.auth(_fake_jwt())
    return scraper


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
        f"{DETAILS_URL_PREFIX}{json.loads(lista)['content'][0]['numeroProcesso']}",
        body=load_sample("jusbr", f"cpopg/{sample}_details.json"),
        status=200,
        content_type="application/json",
    )


@responses.activate(registry=OrderedRegistry)
def test_cpopg_typical_single_processo(mocker):
    """Um CNJ formatado -> 1 lista (so com digitos, pelo matcher) + 1 detalhes -> DataFrame com colunas do parser."""
    mocker.patch("time.sleep")
    scraper = _authenticated_scraper()
    _lista_e_detalhes("typical_single", NEUTRAL_CNJ_1_DIGITS)

    df = scraper.cpopg(NEUTRAL_CNJ_1)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    # Happy path emite essas colunas (parse_process_details_response).
    assert {"processo", "numeroProcesso", "idCodexTribunal", "detalhes"} <= set(df.columns)
    # Sem fallback, processo_pesquisado nao aparece — primeira coluna e
    # ``processo`` (insertion order do dict do parser).
    assert df.columns[0] == "processo"
    assert df.iloc[0]["processo"] == NEUTRAL_CNJ_1_DIGITS
    # A PDPJ recusa User-Agent que não é de navegador, e o default do core é ``juscraper/<versão>``.
    assert {chamada.request.headers["User-Agent"] for chamada in responses.calls} == {USER_AGENT}


@responses.activate(registry=OrderedRegistry)
def test_cpopg_lista_de_cnjs(mocker):
    """``id_cnj`` como ``list[str]`` -> 2 listas + 2 detalhes em ordem."""
    mocker.patch("time.sleep")
    scraper = _authenticated_scraper()
    _lista_e_detalhes("list_two_first", NEUTRAL_CNJ_1_DIGITS)
    _lista_e_detalhes("list_two_second", NEUTRAL_CNJ_2_DIGITS)

    df = scraper.cpopg([NEUTRAL_CNJ_1, NEUTRAL_CNJ_2])

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 2
    assert {"processo", "numeroProcesso", "detalhes"} <= set(df.columns)
    assert sorted(df["processo"].tolist()) == sorted([NEUTRAL_CNJ_1_DIGITS, NEUTRAL_CNJ_2_DIGITS])


@responses.activate(registry=OrderedRegistry)
def test_cpopg_no_results(mocker):
    """CNJ inexistente: a API responde 404 -> fallback com ``processo_pesquisado``."""
    mocker.patch("time.sleep")
    scraper = _authenticated_scraper()

    responses.add(
        responses.GET,
        LIST_URL,
        json={"erro": "Processo não encontrado"},
        status=404,
        match=[query_param_matcher({"numeroProcesso": NEUTRAL_CNJ_1_DIGITS})],
    )

    df = scraper.cpopg(NEUTRAL_CNJ_1)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    # Followup 2 da #141: ``processo`` (canonico) presente em fallbacks.
    assert {"processo", "processo_pesquisado", "status_consulta"} <= set(df.columns)
    # Fallback dispara a reordenacao -> primeira coluna e processo_pesquisado.
    assert df.columns[0] == "processo_pesquisado"
    assert df.iloc[0]["status_consulta"] == "Nao encontrado na lista inicial"
    assert df.iloc[0]["processo"] == NEUTRAL_CNJ_1_DIGITS
    assert df.iloc[0]["processo_pesquisado"] == NEUTRAL_CNJ_1_DIGITS


@responses.activate(registry=OrderedRegistry)
@pytest.mark.parametrize("numero", ["abcde", "123", "", " ", f"{NEUTRAL_CNJ_1}x"])
def test_cpopg_numero_solto_invalido_levanta_sem_http(mocker, numero):
    """O número solto inválido levanta no schema; antes, saía a linha ``"CNJ Invalido"`` (sem dígito) ou ia à API."""
    scraper = _authenticated_scraper()
    pedido = mocker.patch.object(scraper, "_request_with_retry")

    with pytest.raises(ValidationError, match="número de processo inválido"):
        scraper.cpopg(numero)
    pedido.assert_not_called()


@responses.activate(registry=OrderedRegistry)
def test_cpopg_item_invalido_da_lista_vira_entrada_invalida_sem_http(mocker):
    """Na lista, o número inválido sai ``entrada_invalida`` e entra no aviso; antes, ``"123"`` ia à API."""
    mocker.patch("time.sleep")
    scraper = _authenticated_scraper()
    responses.add(
        responses.GET,
        LIST_URL,
        json={"erro": "Processo não encontrado"},
        status=404,
        match=[query_param_matcher({"numeroProcesso": NEUTRAL_CNJ_1_DIGITS})],
    )

    with pytest.warns(UserWarning, match="entrada_invalida"):
        df = scraper.cpopg([NEUTRAL_CNJ_1, "123", None])

    linhas = df.set_index("processo_pesquisado", drop=False)
    assert linhas.loc[NEUTRAL_CNJ_1_DIGITS, "status_consulta"] == "Nao encontrado na lista inicial"
    invalidas = df[df["motivo_falha"] == "entrada_invalida"]
    assert invalidas["processo_pesquisado"].tolist() == ["123", None]
    assert len(responses.calls) == 1


def test_cpopg_sem_auth_levanta_runtime_error():
    """Sem ``auth(token)`` previo, ``cpopg`` aborta antes de qualquer HTTP."""
    scraper = jus.scraper("jusbr")
    with pytest.raises(RuntimeError, match=r"[Aa]utentica"):
        scraper.cpopg(NEUTRAL_CNJ_1)


def test_kwarg_desconhecido_e_rejeitado():
    """Kwarg desconhecido vira ``TypeError`` canonico via ``InputCPOPGJusBR``, com o nome do metodo no prefixo.

    A validacao precede a checagem de auth, por isso o teste nao chama ``auth()``.
    """
    assert_unknown_kwarg_raises(jus.scraper("jusbr").cpopg, "filtro_inexistente", NEUTRAL_CNJ_1)
