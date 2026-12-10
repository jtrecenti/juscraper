"""Contrato da retomada no ``cposg`` do TJMG: cada número vai para a pasta com as linhas dos seus recursos.

O laço próprio de ``tjmg/cposg_download.py`` passou ao laço de itens comum
(``consultar_em_lote``); a parada do captcha continua no ``_Lote``.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import requests
import responses
from responses import matchers

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts.tjmg.cposg_download import _Lote
from tests._helpers import load_sample_bytes

BASE = "https://www4.tjmg.jus.br/juridico/sf"
RESULTADO_URL = f"{BASE}/proc_resultado2.jsp"
PARTES_URL = f"{BASE}/proc_partes_advogados2.jsp"

SINGLE = "00003597920208130205"
MULTI = "50003445720258130461"
NAO_ENCONTRADO = "12345678920208130024"
NUMEROS = [SINGLE, NAO_ENCONTRADO, MULTI]


def _add(url: str, numero: str, sample: str = "", *, body: Exception | None = None) -> None:
    responses.add(
        responses.GET,
        url,
        body=load_sample_bytes("tjmg", f"cposg/{sample}.html") if body is None else body,
        content_type="text/html; charset=ISO-8859-1",
        match=[matchers.query_param_matcher({"listaProcessos": numero})],
    )


def _registrar(numero: str, falha: Exception | None = None) -> None:
    if falha is not None:
        _add(RESULTADO_URL, numero, body=falha)
    elif numero == SINGLE:
        _add(RESULTADO_URL, SINGLE, "resultado_single")
        _add(PARTES_URL, "10000264083767001", "partes_single")
    elif numero == MULTI:
        _add(RESULTADO_URL, MULTI, "resultado_multi")
        _add(PARTES_URL, "10000261492847001", "partes_multi_1")
        _add(PARTES_URL, "10000261492847002", "partes_multi_2")
    else:
        _add(RESULTADO_URL, numero, "resultado_not_found")


def _consultados() -> list[str]:
    """Os números pedidos à página de resultado, na ordem."""
    urls = [urlparse(str(chamada.request.url)) for chamada in responses.calls]
    return [parse_qs(url.query)["listaProcessos"][0] for url in urls if "resultado" in url.path]


@pytest.fixture
def tjmg(mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjmg", sleep_time=0)


@responses.activate
def test_interrompido_retoma_sem_pedir_de_novo_e_da_o_mesmo_resultado(tjmg, tmp_path, mocker):
    """A interrupção no 3º número deixa os dois primeiros na pasta; ``nao_encontrado`` não é pedido de novo."""
    for numero in NUMEROS[:2]:
        _registrar(numero)
    consultar = _Lote.numero

    def interromper_no_terceiro(lote, numero):
        if numero == MULTI:
            raise KeyboardInterrupt
        return consultar(lote, numero)

    interrompido = mocker.patch.object(_Lote, "numero", interromper_no_terceiro)
    pasta = tmp_path / "retomada"
    with pytest.raises(KeyboardInterrupt):
        tjmg.cposg(NUMEROS, retomada=pasta)
    mocker.stop(interrompido)
    assert tjmg.cposg_parse(str(pasta))["id_cnj"].tolist() == NUMEROS[:2]

    responses.reset()
    _registrar(MULTI)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        resultado = tjmg.cposg(NUMEROS, retomada=pasta)
    assert _consultados() == [MULTI]

    for numero in NUMEROS[:2]:
        _registrar(numero)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        sem_pasta = tjmg.cposg(NUMEROS)
    pd.testing.assert_frame_equal(resultado, sem_pasta, check_dtype=False)


@responses.activate
def test_falha_passageira_e_pedida_de_novo(tjmg, tmp_path):
    _registrar(SINGLE)
    _registrar(NAO_ENCONTRADO)
    _registrar(MULTI, requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=f"processo {MULTI}: conexao"):
        primeira = tjmg.cposg(NUMEROS, retomada=pasta)
    assert primeira["motivo_falha"].tolist()[1:] == ["nao_encontrado", "conexao"]

    responses.reset()
    _registrar(MULTI)
    with pytest.warns(UserWarning, match="nao_encontrado") as avisos:
        segunda = tjmg.cposg(NUMEROS, retomada=pasta)

    assert _consultados() == [MULTI]
    assert "conexao" not in str(avisos[0].message)
    assert segunda["processo_interno"].tolist()[2:] == ["1.0000.26.149284-7/001", "1.0000.26.149284-7/002"]


@responses.activate
def test_outra_lista_e_recusada_antes_de_pedir(tjmg, tmp_path):
    for numero in NUMEROS:
        _registrar(numero)
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="nao_encontrado"):
        tjmg.cposg(NUMEROS, retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="id_cnj"):
        tjmg.cposg(NUMEROS[::-1], retomada=pasta)
    assert not responses.calls


@responses.activate
def test_download_devolve_a_pasta_que_o_parse_le(tjmg, tmp_path):
    for numero in NUMEROS:
        _registrar(numero)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        pasta = tjmg.cposg_download(NUMEROS, retomada=tmp_path / "retomada")
    assert pasta == str(tmp_path / "retomada")
    lida = tjmg.cposg_parse(pasta)
    responses.reset()

    with pytest.warns(UserWarning, match="nao_encontrado"):
        pd.testing.assert_frame_equal(tjmg.cposg(NUMEROS, retomada=pasta), lida)
    assert not responses.calls
    assert lida["id_cnj"].tolist() == [SINGLE, NAO_ENCONTRADO, MULTI, MULTI]
    assert lida["partes"][0][0]["advogados"] == [{"oab": "165085N/MG", "nome": "LUIS FERNANDO BATISTA"}]
