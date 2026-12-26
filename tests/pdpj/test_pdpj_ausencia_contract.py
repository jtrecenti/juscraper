"""Como o PDPJ diz "não há registro", e como o raspador lê cada forma.

Medido em campo, com token válido: a página seguinte à última da ``pesquisa``
vem como 404 com ``{code, message}``. O CNJ inexistente responde 404 com
"Processo informado não existe no ambiente consultado." em todos os endpoints
por processo (``/processos/{n}``, ``/existe``, ``/documentos``, ``/movimentos``,
``/partes``), nunca 401, e 404 com "Não foram encontrados registros" na
``pesquisa`` por ``numeroProcesso`` (@jtrecenti, 25/12/2026, #1393).

Em setembro de 2026, o processo fora do índice do data lake respondia 500 nos
endpoints por processo e 404 na ``pesquisa``; esse caso não foi medido de novo.
O 500 sozinho não distingue ausência de pane, por isso o raspador só marca o
processo como ausente com os dois sinais juntos.
"""
from __future__ import annotations

import json
import warnings

import pytest
import requests
import responses

from juscraper.aggregators.pdpj.download import BASE_URL
from juscraper.aggregators.pdpj.linhas import linha_cpopg_vazia
from juscraper.core.exceptions import ColetaParcialError, RetryExhaustedError
from juscraper.core.failures import MOTIVOS_FALHA
from tests._helpers import chamadas_para, load_sample, url_enviada
from tests.pdpj._raspador import (
    METODOS_DE_LISTA,
    OUTRO,
    OUTRO_CNJ,
    PROC,
    PROCESSO_INEXISTENTE,
    SEM_REGISTROS,
    _mk_scraper,
)

PESQUISA = f"{BASE_URL}/processos"


def _mock(url: str, status: int = 200, body: str = "") -> None:
    responses.add(responses.GET, url, body=body, status=status, content_type="application/json")


def _pagina_1() -> None:
    _mock(PESQUISA, body=load_sample("pdpj", "pesquisa/single_page.json"))


def test_nao_encontrado_esta_no_vocabulario():
    assert "nao_encontrado" in MOTIVOS_FALHA


# ---------------------------------------------------------------------
# página terminal da pesquisa
# ---------------------------------------------------------------------

@responses.activate
def test_pesquisa_404_depois_da_ultima_pagina_encerra_a_coleta():
    _pagina_1()
    _mock(PESQUISA, status=404, body=SEM_REGISTROS)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = _mk_scraper().pesquisa(tribunal="TRF1")

    assert len(df) == 1
    assert len(chamadas_para(PESQUISA)) == 2
    assert "searchAfter" in url_enviada(responses.calls[1].request)


@responses.activate
def test_pesquisa_404_na_primeira_pagina_devolve_vazio():
    _mock(PESQUISA, status=404, body=SEM_REGISTROS)

    df = _mk_scraper().pesquisa(numero_processo=OUTRO)

    assert df.empty
    assert len(chamadas_para(PESQUISA)) == 1


@pytest.mark.parametrize(("status", "erro"), [(403, requests.HTTPError), (500, RetryExhaustedError)])
@responses.activate
def test_pesquisa_outro_status_na_pagina_2_continua_levantando(status, erro):
    _pagina_1()
    _mock(PESQUISA, status=status)

    with pytest.raises(ColetaParcialError) as parcial:
        _mk_scraper().pesquisa(tribunal="TRF1")

    assert isinstance(parcial.value.__cause__, erro)
    assert len(parcial.value.resultado) == 1
    assert "faltam as pedidas da 2 em diante" in str(parcial.value)


@responses.activate
def test_pesquisa_401_na_pagina_2_propaga():
    """O 401 sobe como veio, sem ``ColetaParcialError``: repetir a chamada não resolve sem novo token."""
    _pagina_1()
    _mock(PESQUISA, status=401)

    with pytest.raises(requests.HTTPError) as erro:
        _mk_scraper().pesquisa(tribunal="TRF1")

    assert erro.value.response.status_code == 401


# Os 404 dos endpoints por processo estão em test_pdpj_failure_contract.py,
# ao lado dos demais motivos da linha de falha.


# ---------------------------------------------------------------------
# processo ausente: 404 do CNJ inexistente, ou 500 confirmado pela pesquisa
# ---------------------------------------------------------------------

@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_404_do_cnj_inexistente_sai_nao_encontrado_sem_pesquisa(metodo):
    sufixo = METODOS_DE_LISTA[metodo][0]
    _mock(f"{BASE_URL}/processos/{OUTRO}{sufixo}", status=404, body=PROCESSO_INEXISTENTE)

    with pytest.warns(UserWarning, match=f"processo {OUTRO_CNJ}: nao_encontrado"):
        df = getattr(_mk_scraper(), metodo)([OUTRO])

    assert len(responses.calls) == 1
    assert df["motivo_falha"].tolist() == ["nao_encontrado"]


@pytest.mark.parametrize(
    "corpo", ["<html>Not Found</html>", SEM_REGISTROS, ""], ids=["html", "sem_registros", "vazio"]
)
@pytest.mark.parametrize("metodo", [*METODOS_DE_LISTA, "existe"])
@responses.activate
def test_404_sem_a_mensagem_do_processo_e_falha_que_a_retomada_pede_de_novo(metodo, corpo, tmp_path):
    """Um 404 de roteamento não diz que o processo não existe; antes, só o ``existe`` separava os dois."""
    sufixo, sample = METODOS_DE_LISTA.get(metodo, ("/existe", None))
    endpoint = f"{BASE_URL}/processos/{OUTRO}{sufixo}"
    _mock(endpoint, status=404, body=corpo)
    _mock(endpoint, body="true" if sample is None else load_sample("pdpj", sample))
    consultar = getattr(_mk_scraper(), metodo)

    with pytest.warns(UserWarning, match=f"processo {OUTRO_CNJ}: http_404"):
        falha = consultar([OUTRO], retomada=tmp_path / "r")
    assert falha["motivo_falha"].tolist() == ["http_404"]

    retomado = consultar([OUTRO], retomada=tmp_path / "r")

    assert len(chamadas_para(endpoint)) == 2
    assert retomado["motivo_falha"].isna().all()


@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_500_com_pesquisa_404_para_na_primeira_tentativa(metodo, esperas_do_backoff):
    sufixo, _sample = METODOS_DE_LISTA[metodo]
    endpoint = f"{BASE_URL}/processos/{OUTRO}{sufixo}"
    _mock(endpoint, status=500)
    _mock(PESQUISA, status=404, body=SEM_REGISTROS)

    with pytest.warns(UserWarning, match=f"processo {OUTRO_CNJ}: nao_encontrado"):
        df = getattr(_mk_scraper(), metodo)(OUTRO)

    assert len(chamadas_para(endpoint)) == 1
    assert len(chamadas_para(PESQUISA)) == 1
    assert f"numeroProcesso={OUTRO}" in url_enviada(responses.calls[1].request)
    assert df["motivo_falha"].tolist() == ["nao_encontrado"]
    esperas_do_backoff.assert_not_called()


@responses.activate
def test_500_com_pesquisa_200_retenta_pelo_perfil():
    endpoint = f"{BASE_URL}/processos/{PROC}/documentos"
    _mock(endpoint, status=500)
    _pagina_1()

    with pytest.warns(UserWarning, match="retry_esgotado_500"):
        df = _mk_scraper().documentos(PROC)

    assert len(chamadas_para(endpoint)) == 6
    assert len(chamadas_para(PESQUISA)) == 1
    assert df["motivo_falha"].tolist() == ["retry_esgotado_500"]


@responses.activate
def test_500_passageiro_com_pesquisa_200_entrega_o_processo():
    endpoint = f"{BASE_URL}/processos/{PROC}/documentos"
    _mock(endpoint, status=500)
    _mock(endpoint, body=load_sample("pdpj", "documentos/lista_normal.json"))
    _pagina_1()

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = _mk_scraper().documentos(PROC)

    assert len(chamadas_para(endpoint)) == 2
    assert df["motivo_falha"].isna().all()


@pytest.mark.parametrize("status", [502, 403])
@responses.activate
def test_500_com_falha_da_propria_pesquisa_retenta_pelo_perfil(status):
    endpoint = f"{BASE_URL}/processos/{PROC}/partes"
    _mock(endpoint, status=500)
    _mock(PESQUISA, status=status)

    with pytest.warns(UserWarning, match="retry_esgotado_500"):
        df = _mk_scraper().partes(PROC)

    assert len(chamadas_para(endpoint)) == 6
    # Uma tentativa só na confirmação, mesmo com status retentável.
    assert len(chamadas_para(PESQUISA)) == 1
    assert df["motivo_falha"].tolist() == ["retry_esgotado_500"]


@responses.activate
def test_500_com_pesquisa_401_interrompe():
    _mock(f"{BASE_URL}/processos/{PROC}/movimentos", status=500)
    _mock(PESQUISA, status=401)

    with pytest.raises(requests.HTTPError) as erro:
        _mk_scraper().movimentos(PROC)

    assert erro.value.response.status_code == 401


@responses.activate
def test_502_nao_dispara_a_confirmacao():
    endpoint = f"{BASE_URL}/processos/{PROC}/partes"
    _mock(endpoint, status=502)

    with pytest.warns(UserWarning, match="retry_esgotado_502"):
        _mk_scraper().partes(PROC)

    assert len(chamadas_para(endpoint)) == 6
    assert len(chamadas_para(PESQUISA)) == 0


@responses.activate
def test_confirmacao_vale_por_processo():
    """Cada processo tem a própria confirmação; a do primeiro não vale para o segundo."""
    _mock(f"{BASE_URL}/processos/{OUTRO}/documentos", status=500)
    _mock(PESQUISA, status=404, body=SEM_REGISTROS)
    _mock(f"{BASE_URL}/processos/{PROC}/documentos", status=500)
    _pagina_1()

    with pytest.warns(UserWarning, match="2 consulta"):
        df = _mk_scraper().documentos([OUTRO, PROC])

    assert df["motivo_falha"].tolist() == ["nao_encontrado", "retry_esgotado_500"]
    assert len(chamadas_para(PESQUISA)) == 2


# ---------------------------------------------------------------------
# 404 sem o corpo medido não é "sem registros"
# ---------------------------------------------------------------------

@pytest.mark.parametrize(
    "corpo",
    ["<html>Not Found</html>", json.dumps({"code": 404, "message": "Recurso inexistente"}), ""],
    ids=["html", "outra_mensagem", "vazio"],
)
@responses.activate
def test_pesquisa_404_sem_o_corpo_medido_levanta(corpo):
    """Um 404 de roteamento (URL base trocada, gateway) não pode virar busca vazia."""
    _mock(PESQUISA, status=404, body=corpo)

    with pytest.raises(requests.HTTPError):
        _mk_scraper().pesquisa(tribunal="TRF1")


@responses.activate
def test_500_com_pesquisa_404_sem_o_corpo_medido_retenta_pelo_perfil():
    endpoint = f"{BASE_URL}/processos/{PROC}/documentos"
    _mock(endpoint, status=500)
    _mock(PESQUISA, status=404, body="<html>Not Found</html>")

    with pytest.warns(UserWarning, match="retry_esgotado_500"):
        df = _mk_scraper().documentos(PROC)

    assert len(chamadas_para(endpoint)) == 6
    assert df["motivo_falha"].tolist() == ["retry_esgotado_500"]


# ---------------------------------------------------------------------
# existe: a ausência é a resposta, e não falha (#1447)
# ---------------------------------------------------------------------

EXISTE = f"{BASE_URL}/processos/{OUTRO}/existe"


@responses.activate
def test_existe_404_do_cnj_inexistente_e_false():
    _mock(EXISTE, status=404, body=PROCESSO_INEXISTENTE)
    s = _mk_scraper()

    assert s.existe(OUTRO) is False
    df = s.existe([OUTRO])

    assert df.to_dict("records") == [{"processo": OUTRO_CNJ, "existe": False, "motivo_falha": None}]
    assert len(responses.calls) == 2


@responses.activate
def test_existe_500_com_pesquisa_404_e_false(esperas_do_backoff):
    _mock(EXISTE, status=500)
    _mock(PESQUISA, status=404, body=SEM_REGISTROS)
    s = _mk_scraper()

    assert s.existe(OUTRO) is False
    df = s.existe([OUTRO])

    assert df.to_dict("records") == [{"processo": OUTRO_CNJ, "existe": False, "motivo_falha": None}]
    assert len(chamadas_para(EXISTE)) == 2
    esperas_do_backoff.assert_not_called()


@pytest.mark.parametrize("corpo", ["<html>Not Found</html>", SEM_REGISTROS, ""], ids=["html", "sem_registros", "vazio"])
@responses.activate
def test_existe_404_sem_a_mensagem_do_processo_continua_erro(corpo):
    """Um 404 de roteamento não diz que o processo não existe; na lista, a retomada o pede de novo."""
    _mock(EXISTE, status=404, body=corpo)
    s = _mk_scraper()

    with pytest.raises(requests.HTTPError):
        s.existe(OUTRO)
    with pytest.warns(UserWarning, match=f"processo {OUTRO_CNJ}: http_404"):
        df = s.existe([OUTRO])

    assert df.to_dict("records") == [{"processo": OUTRO_CNJ, "existe": None, "motivo_falha": "http_404"}]


@responses.activate
def test_processo_ausente_da_pasta_da_0_7_0_sai_nao_encontrado(tmp_path, mocker):
    """A 0.7.0 gravava a lista vazia com ``motivo_falha`` ``None``; ela não é pedida de novo e sai com o motivo."""
    _mock(f"{BASE_URL}/processos/{OUTRO}", body="[]")
    pasta = tmp_path / "cpopg"
    s = _mk_scraper()
    antiga = linha_cpopg_vazia(OUTRO_CNJ, "Nao encontrado")
    mocker.patch("juscraper.aggregators.pdpj.client.linha_nao_encontrada", return_value=antiga)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        s.cpopg([OUTRO], retomada=pasta)
    responses.calls.reset()

    with pytest.warns(UserWarning, match="nao_encontrado"):
        df = s.cpopg([OUTRO], retomada=pasta)

    assert df["motivo_falha"].tolist() == ["nao_encontrado"]
    assert not responses.calls
