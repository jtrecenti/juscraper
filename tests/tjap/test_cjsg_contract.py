"""Offline contract tests for TJAP cjsg."""
import json

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjap.exceptions import TJAPApiError, TJAPSecurityCheckError
from tests._helpers import load_sample, relogio_do_intervalo

BASE = "https://tucujuris.tjap.jus.br/api/publico/consultar-jurisprudencia"
CJSG_MIN_COLUMNS = {"processo", "numero_acordao", "classe", "relator", "data_julgamento", "ementa"}


def _payload(
    pesquisa: str,
    *,
    offset: int = 0,
    orgao: str = "0",
    numero_processo: str | None = None,
    numero_acordao: str | None = None,
    numero_ano: str | None = None,
    palavras_exatas: bool = False,
    relator: str | None = None,
    secretaria: str | None = None,
    classe: str | None = None,
    votacao: str = "0",
    origem: str | None = None,
) -> dict:
    payload: dict[str, object] = {
        "orgao": orgao,
        "ementa": pesquisa,
        "votacao": votacao,
        "tipo_jurisprudencia": None,
    }
    if offset > 0:
        payload["offset"] = offset
    if numero_processo:
        payload["numeroCNJ"] = numero_processo
    if numero_acordao:
        payload["numeroAcordao"] = numero_acordao
    if numero_ano:
        payload["numeroAno"] = numero_ano
    if palavras_exatas:
        payload["palavrasExatas"] = True
    if relator:
        payload["relator"] = relator
    if secretaria:
        payload["secretaria"] = secretaria
    if classe:
        payload["classe"] = classe
    if origem:
        payload["origem"] = origem
    return payload


def _add_page(pesquisa: str, sample_path: str, **kwargs) -> None:
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjap", sample_path),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload(pesquisa, **kwargs))],
    )


@responses.activate
def test_cjsg_typical_com_paginacao(mocker):
    """Typical multi-page query returns a DataFrame with the minimum schema."""
    mocker.patch("time.sleep")
    _add_page("dano moral", "cjsg/results_normal_page_01.json")
    _add_page("dano moral", "cjsg/results_normal_page_02.json", offset=20)

    df = jus.scraper("tjap").cjsg("dano moral", paginas=range(1, 3))

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0


@responses.activate
def test_cjsg_single_page(mocker):
    """Single requested page returns parsed records."""
    mocker.patch("time.sleep")
    _add_page("mandado de seguranca", "cjsg/single_page.json")

    df = jus.scraper("tjap").cjsg("mandado de seguranca", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0


@responses.activate
def test_cjsg_no_results(mocker):
    """Zero-result query returns an empty DataFrame instead of raising."""
    mocker.patch("time.sleep")
    _add_page("juscraper_probe_zero_hits_xyzqwe", "cjsg/no_results.json")

    df = jus.scraper("tjap").cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert df.empty


@responses.activate
def test_cjsg_security_check_raises(mocker):
    """A 'verificação de segurança' error envelope raises instead of returning empty."""
    mocker.patch("time.sleep")
    _add_page("dano moral", "cjsg/security_check_failed.json")

    with pytest.raises(TJAPSecurityCheckError) as exc_info:
        jus.scraper("tjap").cjsg("dano moral", paginas=1)

    message = str(exc_info.value)
    assert "A verificação de segurança falhou" in message
    assert "Turnstile" in message
    assert "#279" in message


@responses.activate
def test_cjsg_generic_error_raises(mocker):
    """Any other ERRO envelope raises TJAPApiError carrying the backend message.

    O único envelope de erro observado é o da verificação de segurança; o
    Turnstile barra a busca antes de qualquer outro erro, então o envelope
    genérico é o real com outra ``mensagem``.
    """
    mocker.patch("time.sleep")
    envelope = json.loads(load_sample("tjap", "cjsg/security_check_failed.json"))
    envelope["mensagem"] = "Erro interno ao processar a consulta."
    responses.add(
        responses.POST,
        BASE,
        json=envelope,
        match=[json_params_matcher(_payload("dano moral"))],
    )

    with pytest.raises(TJAPApiError) as exc_info:
        jus.scraper("tjap").cjsg("dano moral", paginas=1)

    assert not isinstance(exc_info.value, TJAPSecurityCheckError)
    assert "Erro interno ao processar a consulta." in str(exc_info.value)


@responses.activate
def test_cjsg_pagina_repetida_sai_uma_vez(mocker):
    """Sem o total, a seleção não é cortada, mas a página pedida duas vezes sai num pedido só."""
    mocker.patch("time.sleep")
    _add_page("dano moral", "cjsg/results_normal_page_02.json", offset=20)

    brutos = jus.scraper("tjap").cjsg_download("dano moral", paginas=[2, 2])

    assert len(responses.calls) == 1
    assert len(brutos) == 1


@responses.activate
def test_cjsg_pausa_de_sleep_time_so_entre_as_paginas(mocker):
    """Três páginas, duas pausas: a primeira não espera, e a última não espera depois de chegar."""
    pausas = relogio_do_intervalo(mocker)
    _add_page("dano moral", "cjsg/results_normal_page_01.json")
    _add_page("dano moral", "cjsg/results_normal_page_02.json", offset=20)
    _add_page("dano moral", "cjsg/single_page.json", offset=40)

    brutos = jus.scraper("tjap", sleep_time=0.25).cjsg_download("dano moral")

    assert len(brutos) == 3
    assert pausas == [0.25, 0.25]


# --- Conferência de cada resposta (CONTRIBUTING > Conferência de cada resposta) ---


@responses.activate
def test_cjsg_paginas_none_pagina_que_repete_a_anterior_levanta(mocker):
    """O portal ignora o ``offset`` e devolve a página 1 de novo, cheia.

    Antes, com ``paginas=None``, o laço seguia enquanto a página viesse cheia:
    a mesma página entrava no resultado a cada volta, sem fim.
    """
    mocker.patch("time.sleep")
    _add_page("dano moral", "cjsg/results_normal_page_01.json")
    _add_page("dano moral", "cjsg/results_normal_page_01.json", offset=20)

    with pytest.raises(PaginaInesperadaError, match="repete os itens da página 1") as info:
        jus.scraper("tjap").cjsg_download("dano moral")

    assert info.value.pagina == 2
    assert len(responses.calls) == 2


@pytest.mark.parametrize(
    "corpo",
    [
        pytest.param({"ambiente": "producao", "status": "OK"}, id="ok_sem_dados"),
        pytest.param({"ambiente": "producao", "status": "OK", "dados": None}, id="dados_nulo"),
        pytest.param([], id="lista"),
    ],
)
@responses.activate
def test_cjsg_resposta_sem_a_lista_de_resultados_levanta(mocker, corpo):
    """Resposta 200 sem ``dados`` nem o envelope de busca vazia: antes, saía como busca vazia."""
    mocker.patch("time.sleep")
    responses.add(responses.POST, BASE, json=corpo, status=200)

    with pytest.raises(PaginaInesperadaError, match="não é a página de resultados") as info:
        jus.scraper("tjap").cjsg("dano moral", paginas=1)

    assert info.value.pagina == 1


@responses.activate
def test_cjsg_pagina_alem_do_fim_vazia_e_aceita(mocker):
    """Sem o total, a página pedida além do fim volta com o envelope de busca vazia, sem erro."""
    mocker.patch("time.sleep")
    _add_page("dano moral", "cjsg/results_normal_page_01.json")
    _add_page("dano moral", "cjsg/no_results.json", offset=20)

    df = jus.scraper("tjap").cjsg("dano moral", paginas=range(1, 3))

    assert len(df) == 20


@responses.activate
def test_cjsg_resposta_html_no_lugar_do_json_levanta(mocker):
    """Uma página HTML (manutenção) no endpoint JSON levanta como página inesperada, não ``JSONDecodeError``."""
    mocker.patch("time.sleep")
    responses.add(responses.POST, BASE, body="<html><body>Manutenção</body></html>", status=200,
                  content_type="text/html")

    with pytest.raises(PaginaInesperadaError, match="não é a página de resultados"):
        jus.scraper("tjap").cjsg("dano moral", paginas=1)


@responses.activate
def test_recusa_sem_criterio_traz_a_mensagem_sem_a_pilha_do_servidor():
    """"Parametros insuficientes" vem com a pilha PHP em ``detalhe``; o texto do erro fica só com a mensagem.

    A busca sem critério é recusada antes, no schema; aqui o portal recusa uma
    busca que passou por ele, como faria com uma combinação que deixasse de aceitar.
    """
    _add_page("dano moral", "cjsg/parametros_insuficientes.json")

    with pytest.raises(TJAPApiError) as erro:
        jus.scraper("tjap").cjsg_download("dano moral", paginas=1)

    assert str(erro.value) == "TJAP (Tucujuris) devolveu erro: 'Parametros insuficientes para a consulta.'."
    assert erro.value.detalhe
    assert "Application.run" in erro.value.detalhe


@pytest.mark.parametrize(
    ("sample", "erro", "mensagem"),
    [
        ("cjsg/parametros_insuficientes.json", TJAPApiError, "Parametros insuficientes para a consulta."),
        ("cjsg/security_check_failed.json", TJAPSecurityCheckError, "A verificação de segurança falhou"),
    ],
)
def test_cjsg_parse_do_envelope_de_erro_levanta_como_o_download(sample, erro, mensagem):
    """O ``cjsg_parse`` sobre o envelope de erro salvo levanta o erro do download, e não devolve busca vazia."""
    with pytest.raises(erro) as levantado:
        jus.scraper("tjap").cjsg_parse([json.loads(load_sample("tjap", sample))])

    assert levantado.value.mensagem == mensagem


def test_cjsg_parse_da_busca_vazia_continua_vazio():
    """O envelope ``ERRO`` de "Nenhum resultado encontrado." é busca vazia, e não erro."""
    df = jus.scraper("tjap").cjsg_parse([json.loads(load_sample("tjap", "cjsg/no_results.json"))])

    assert df.empty
