"""Resposta inválida da API do TJMT: erro com a URL e o corpo, ``TJMTResponseError`` e ``motivo_falha``.

O tipo publicado ``TJMTResponseError`` continua; o corpo que não é JSON, ou
não é objeto, sai também como ``InvalidJSONResponseError``, como nos demais
portais JSON (``CONTRIBUTING.md`` > **Corpo JSON**).
"""

import pickle

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import InvalidJSONResponseError
from juscraper.core.failures import motivo_falha
from juscraper.courts.tjmt.download import TJMTResponseError
from tests._helpers import chamadas_para
from tests.tjmt.test_cjsg_contract import API_URL, _add_config

HTML = "<html><body>Sistema do TJMT indisponivel</body></html>"
ENVELOPE_DE_ERRO = '{"success": false, "errorMessage": "Falha interna na consulta", "value": null}'


@pytest.mark.parametrize(
    ("corpo", "content_type", "tentativas", "forma_errada"),
    [
        # O perfil ``busca`` exige JSON: o HTML é retentado antes de levantar.
        (HTML, "text/html", 3, False),
        ("[]", "application/json", 1, True),
    ],
    ids=["html-200", "lista-no-topo"],
)
@responses.activate
def test_corpo_que_nao_e_objeto_json_sai_json_invalido_com_url_e_corpo(
    mocker, corpo, content_type, tentativas, forma_errada
):
    mocker.patch("time.sleep")
    _add_config()
    responses.add(responses.GET, API_URL, body=corpo, status=200, content_type=content_type)

    with pytest.raises(TJMTResponseError) as info:
        jus.scraper("tjmt").cjsg("dano moral", paginas=1)

    erro = info.value
    assert isinstance(erro, InvalidJSONResponseError)
    assert erro.url.startswith(API_URL)
    assert API_URL in str(erro)
    assert corpo in str(erro)
    assert erro.attempts == tentativas
    # ``TJMTJSONInvalidoError`` é refeito do erro original e guarda todos os atributos dele.
    original = erro.__cause__
    assert isinstance(original, InvalidJSONResponseError)
    assert erro.forma_errada is forma_errada
    assert vars(erro) == vars(original)
    assert erro.args == original.args
    assert len(chamadas_para(API_URL)) == tentativas
    assert motivo_falha(erro) == "json_invalido"
    # A cópia do erro levantado, com a causa encadeada; copy e deepcopy da
    # classe ficam em ``tests/core/test_exceptions.py``.
    copia = pickle.loads(pickle.dumps(erro))
    assert type(copia) is type(erro)
    assert str(copia) == str(erro)


@responses.activate
def test_envelope_de_erro_traz_url_e_corpo_na_mensagem(mocker):
    mocker.patch("time.sleep")
    _add_config()
    responses.add(responses.GET, API_URL, body=ENVELOPE_DE_ERRO, status=200, content_type="application/json")

    with pytest.raises(TJMTResponseError, match="retornou erro") as info:
        jus.scraper("tjmt").cjsg("dano moral", paginas=1)

    erro = info.value
    assert not isinstance(erro, InvalidJSONResponseError)
    assert API_URL in str(erro)
    assert "errorMessage: 'Falha interna na consulta'" in str(erro)
    assert "status 200" in str(erro)
    assert f"Início do corpo: {ENVELOPE_DE_ERRO!r}" in str(erro)
    # Envelope de erro da API não é corpo fora do JSON esperado: fica fora do
    # vocabulário, como os envelopes de erro do TJRS e do TJAP.
    with pytest.raises(TypeError):
        motivo_falha(erro)
    copia = pickle.loads(pickle.dumps(erro))
    assert type(copia) is TJMTResponseError
    assert str(copia) == str(erro)
