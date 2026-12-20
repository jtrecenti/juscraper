"""Contratos offline da API atual de jurisprudência do TJMT."""
import json
from typing import Any, cast

import numpy as np
import pytest
import requests
import responses
from pydantic import ValidationError
from responses.registries import OrderedRegistry

from juscraper.core.exceptions import ColetaParcialError, RetryExhaustedError
from juscraper.courts.tjmt.client import TJMTScraper
from juscraper.courts.tjmt.download import (
    MAX_RESULTS,
    PRODUCTION_API_URL,
    TJMTResponseError,
    baixar_cjsg,
    montar_busca,
)
from juscraper.courts.tjmt.schemas import InputCJSGTJMT
from tests._helpers import urls_enviadas
from tests.tjmt.test_cjsg_contract import API_URL


def _inp(pesquisa: str, **campos: Any) -> InputCJSGTJMT:
    """A entrada de ``baixar_cjsg`` validada pelo schema, com as datas já em ISO.

    O download confia na entrada validada; a recusa de entrada inválida se
    confere pelo método público, mais abaixo.
    """
    return InputCJSGTJMT(pesquisa=pesquisa, **campos)


def _baixar(inp: InputCJSGTJMT, request_fn: Any) -> list:
    """``baixar_cjsg`` da busca que ``montar_busca`` monta para ``inp`` com ``request_fn``."""
    return baixar_cjsg(inp, montar_busca(inp, request_fn=request_fn))


class _RequestRecorder:
    def __init__(self, pages: list[object]):
        self.pages = pages
        self.calls: list[tuple[str, str, dict]] = []

    def __call__(self, method: str, url: str, **kwargs) -> "_Response":
        self.calls.append((method, url, kwargs))
        body = self.pages[int(kwargs["params"]["indicePagina"])]
        return _Response(body if isinstance(body, str) else json.dumps(body))


class _Response(requests.Response):
    def __init__(self, text: str):
        super().__init__()
        self._body = text

    @property
    def text(self) -> str:
        return self._body

    def json(self, **kwargs: Any) -> Any:
        return json.loads(self._body, **kwargs)


def _page(resultados, *, acordaos=0, decisoes=0, success=True, error_message=None):
    return {
        "value": {
            "resultados": resultados,
            "countAcordaoDocumento": acordaos,
            "countDecisaoMonocratica": decisoes,
        },
        "errorMessage": error_message,
        "success": success,
    }


def _paginas(n, *, acordaos, por_pagina=10):
    """``n`` páginas cheias, de ``por_pagina`` resultados de ``id`` diferente.

    A conferência recusa página vazia ou repetida e, numa busca de várias
    páginas, a página 1 que não traz ``por_pagina`` resultados.
    """
    return [
        _page([{"id": pagina * por_pagina + item} for item in range(por_pagina)], acordaos=acordaos)
        for pagina in range(n)
    ]


def test_downloads_acordaos_with_zero_based_pagination(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder([
        _page([{"tipo": "Acordao", "id": indice} for indice in range(10)], acordaos=11),
        _page([{"tipo": "Acordao", "id": 10}], acordaos=11),
    ])
    pages = _baixar(_inp("dano moral", tamanho_pagina=10), request)

    assert request.calls[0][1] == f"{PRODUCTION_API_URL}/consulta"
    assert request.calls[0][2]["params"] == {
        "indicePagina": 0,
        "quantidadePagina": 10,
        "tipoConsulta": "1",
        "termoDeBusca": "dano moral",
        "tipoBusca": "1",
        "OrdenarPor": "Relevancia",
        "Decrescente": "true",
        "thesaurus": "false",
        "exibirArquivados": "true",
    }
    assert [call[2]["params"]["indicePagina"] for call in request.calls] == [0, 1]
    assert all(call[2]["perfil"] == "busca" for call in request.calls)
    assert request.calls[0][2]["params"]["tipoConsulta"] == "1"
    assert request.calls[0][2]["params"]["termoDeBusca"] == "dano moral"
    assert len(pages) == 2


def test_explicit_non_consecutive_pages_are_converted_to_zero_based(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder(_paginas(3, acordaos=30))

    _baixar(_inp("dano moral", paginas=[1, 3]), request)

    assert [call[2]["params"]["indicePagina"] for call in request.calls] == [0, 2]


def test_integer_pages_downloads_from_first_page_through_requested_page(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder(_paginas(3, acordaos=30))

    scraper = TJMTScraper()
    mocker.patch.object(scraper, "_request_with_retry", side_effect=request)

    # O ``int`` vira ``range`` no método público (``normalize_paginas``).
    scraper.cjsg_download("dano moral", paginas=3)

    assert [call[2]["params"]["indicePagina"] for call in request.calls] == [0, 1, 2]


def test_single_explicit_page_does_not_expand_integer_page(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder(_paginas(3, acordaos=30))

    _baixar(_inp("dano moral", paginas=[3]), request)

    assert [call[2]["params"]["indicePagina"] for call in request.calls] == [2]


def test_exact_multiple_of_page_size_does_not_fetch_extra_page(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder(_paginas(2, acordaos=20))

    _baixar(_inp("dano moral", tamanho_pagina=10), request)

    assert len(request.calls) == 2
    assert [call[2]["params"]["indicePagina"] for call in request.calls] == [0, 1]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"tamanho_pagina": 0}, "greater than or equal to 1"),
        ({"tamanho_pagina": -1}, "greater than or equal to 1"),
        ({"tamanho_pagina": 1.5}, "valid integer"),
        ({"tipo_consulta": "Outro"}, "'Acordao' or 'DecisaoMonocratica'"),
    ],
)
def test_public_rejects_invalid_page_size_and_type_before_network(kwargs, message, mocker):
    scraper = TJMTScraper()
    request = mocker.patch.object(scraper, "_request_with_retry", side_effect=_NoNetwork())

    with pytest.raises(ValidationError, match=message):
        cast(Any, scraper.cjsg_download)("dano moral", paginas=1, **kwargs)

    request.assert_not_called()


def test_downloads_decisoes_with_tipo_consulta_2_and_specific_count(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder([
        _page([{"tipo": "DecisaoMonocratica"}], acordaos=99, decisoes=1),
    ])

    pages = _baixar(_inp("dano moral", tipo_consulta="DecisaoMonocratica", tamanho_pagina=10), request)

    api_call = request.calls[0]
    assert api_call[2]["params"]["tipoConsulta"] == "2"
    assert len(pages) == 1


def test_explicit_pages_are_one_based_and_empty_results_are_valid(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder([_page([], acordaos=0)])

    pages = _baixar(_inp("termo inexistente", paginas=range(1, 2)), request)

    api_call = request.calls[0]
    assert api_call[2]["params"]["indicePagina"] == 0
    assert pages[0]["value"]["resultados"] == []


@pytest.mark.parametrize(
    "response",
    [
        {"success": False, "errorMessage": "erro", "value": None},
        # Isolado: envelope válido em tudo, menos em success.
        {"success": False, "errorMessage": None},
        {"success": True, "errorMessage": "erro", "value": {"resultados": []}},
        {"success": True, "errorMessage": None, "value": {}},
        {"success": True, "errorMessage": None, "value": {"resultados": "não é lista"}},
    ],
)
def test_rejects_invalid_api_envelopes(response):
    request = _RequestRecorder([{**_page([], acordaos=0), **response}])

    with pytest.raises(TJMTResponseError):
        _baixar(_inp("dano moral", paginas=range(1, 2)), request)


def test_rejects_invalid_json_response():
    request = _RequestRecorder(["não é JSON"])

    with pytest.raises(TJMTResponseError, match="JSON válido"):
        _baixar(_inp("dano moral", paginas=range(1, 2)), request)


class _NoNetwork:
    def __call__(self, *_args, **_kwargs):
        raise AssertionError("não deveria haver requisição de rede")


def test_builds_normalized_filters_and_inclusive_publication_interval(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder([_page([], acordaos=0)])

    inp = _inp(
        "dano moral",
        paginas=range(1, 2),
        relator="  João   D'Ávila-Silva ",
        orgao_julgador=" Câmara   Cível ",
        tipo_processo="Cível",
        classe=" Apelação   Cível ",
        data_publicacao_inicio="2024-07-19",
        data_publicacao_fim="2024-07-19",
    )
    _baixar(inp, request)

    api_call = request.calls[0]
    assert api_call[2]["params"] == {
        "indicePagina": 0,
        "quantidadePagina": 10,
        "tipoConsulta": "1",
        "termoDeBusca": "dano moral",
        "tipoBusca": "1",
        "OrdenarPor": "Relevancia",
        "Decrescente": "true",
        "thesaurus": "false",
        "exibirArquivados": "true",
        "periodoDataDe": "2024-07-19",
        "periodoDataAte": "2024-07-19T23:59:59.9999999",
        "fqRelator": "JOAO D'AVILA-SILVA",
        "fqOrgaoJulgador": "CAMARA CIVEL",
        "tipoProcesso": "2",
        "fqTipoProcesso": "APELACAO CIVEL",
    }


def test_public_download_propagates_publication_date_and_filters(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder([_page([], acordaos=0)])
    scraper = TJMTScraper()
    mocker.patch.object(scraper, "_request_with_retry", side_effect=request)

    scraper.cjsg_download(
        "dano moral",
        paginas=1,
        relator="João da Silva",
        orgao_julgador="Primeira Câmara",
        tipo_processo="Criminal",
        data_publicacao_inicio="2024-07-19",
        data_publicacao_fim="2024-07-19",
    )

    api_call = request.calls[0]
    params = api_call[2]["params"]
    assert params["fqRelator"] == "JOAO DA SILVA"
    assert params["fqOrgaoJulgador"] == "PRIMEIRA CAMARA"
    assert params["tipoProcesso"] == "1"
    assert params["periodoDataDe"] == "2024-07-19"
    assert params["periodoDataAte"] == "2024-07-19T23:59:59.9999999"


@pytest.mark.parametrize(
    ("status", "expected_exc"),
    # O 403 é retentável pela política comum, e o 401 não.
    [(401, requests.HTTPError), (403, RetryExhaustedError)],
)
@responses.activate
def test_recusa_da_api_segue_a_politica_http_comum(status, expected_exc, mocker):
    """Sem leitura da configuração do portal: a recusa da API sobe como as outras falhas HTTP."""
    mocker.patch("time.sleep")
    responses.add(responses.GET, API_URL, status=status)

    with pytest.raises(expected_exc):
        TJMTScraper().cjsg_download("dano moral", paginas=1)

    assert {url.split("?")[0] for url in urls_enviadas()} == {API_URL}


@responses.activate(registry=OrderedRegistry)
def test_401_depois_da_pagina_1_vira_coleta_parcial(mocker):
    """O TJMT não pede com credencial de quem usa, e o 401 dele é um status como os outros.

    Com a página 1 baixada, vira ``ColetaParcialError`` com ela, como as
    demais falhas HTTP da página (``docs/_dev/falhas.md`` > **Matriz de falhas**).
    """
    mocker.patch("time.sleep")
    responses.add(responses.GET, API_URL, json=_paginas(1, acordaos=30)[0])
    responses.add(responses.GET, API_URL, status=401)

    with pytest.raises(ColetaParcialError) as erro:
        TJMTScraper().cjsg("dano moral", paginas=range(1, 3))

    assert isinstance(erro.value.__cause__, requests.HTTPError)
    assert erro.value.__cause__.response.status_code == 401
    assert len(erro.value.resultado) == 10
    assert len(responses.calls) == 2


def test_perfil_configuracao_nao_existe_mais():
    """``politica={"configuracao": ...}`` levanta ``ValueError``: o perfil saiu com a leitura da configuração."""
    with pytest.raises(ValueError, match=r"Perfil HTTP desconhecido.*'configuracao'"):
        TJMTScraper(politica={"configuracao": {"timeout": 7}})


def test_public_integer_pages_downloads_from_first_page_through_requested_page(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder(_paginas(3, acordaos=30))
    scraper = TJMTScraper()
    mocker.patch.object(scraper, "_request_with_retry", side_effect=request)

    scraper.cjsg_download("dano moral", paginas=3)

    assert [call[2]["params"]["indicePagina"] for call in request.calls] == [0, 1, 2]


def test_normalizacao_preserva_indicador_ordinal(mocker):
    """Os nomes da API mantêm "ª" e "º"; trocá-los por "A" e "O" zerava a busca."""
    mocker.patch("time.sleep")
    request = _RequestRecorder([_page([], acordaos=0)])

    orgao = "Regime de Cooperação da 2ª Câmara de Direito Público"
    _baixar(_inp("dano moral", paginas=range(1, 2), orgao_julgador=orgao), request)

    api_call = request.calls[0]
    assert api_call[2]["params"]["fqOrgaoJulgador"] == (
        "REGIME DE COOPERACAO DA 2ª CAMARA DE DIREITO PUBLICO"
    )


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2024-07-19", None, {"periodoDataDe": "2024-07-19"}),
        (None, "2024-07-19", {"periodoDataAte": "2024-07-19T23:59:59.9999999"}),
        (
            "2024-07-19",
            "2024-07-20",
            {"periodoDataDe": "2024-07-19", "periodoDataAte": "2024-07-20T23:59:59.9999999"},
        ),
    ],
)
def test_publication_date_bounds_are_optional_and_inclusive(start, end, expected, mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder([_page([], acordaos=0)])

    _baixar(_inp("dano moral", paginas=range(1, 2), data_publicacao_inicio=start, data_publicacao_fim=end), request)

    api_call = request.calls[0]
    params = api_call[2]["params"]
    assert {key: params[key] for key in expected} == expected


@pytest.mark.parametrize(
    ("tipo_processo", "expected"),
    [("Criminal", "1"), ("Civel", "2"), ("Cível", "2")],
)
def test_maps_tipo_processo(tipo_processo, expected, mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder([_page([], acordaos=0)])

    _baixar(_inp("dano moral", paginas=range(1, 2), tipo_processo=tipo_processo), request)

    api_call = request.calls[0]
    assert api_call[2]["params"]["tipoProcesso"] == expected


@pytest.mark.parametrize(
    ("filter_name", "value", "exception"),
    [
        ("relator", 123, ValidationError),
        ("relator", "123", ValidationError),
        ("orgao_julgador", 123, ValidationError),
        ("orgao_julgador", "123", ValidationError),
        ("classe", 123, ValidationError),
        ("classe", "123", ValidationError),
        ("classe", ["Apelação Cível", 123], ValidationError),
        ("classe", ["Apelação Cível", "123"], ValidationError),
        ("classe", "Apelação Cível, Agravo de Instrumento", ValidationError),
        ("classe", ["", " "], ValidationError),
        ("classe", ["Apelação Cível", " "], ValidationError),
        ("tipo_processo", "942", ValidationError),
        ("tipo_processo", "Cível Criminal", ValidationError),
        # A data inválida é recusada pelo pipeline de datas, antes do schema.
        ("data_publicacao_inicio", "2024-99-99", ValueError),
    ],
)
def test_public_rejects_invalid_supported_filters_before_network(filter_name, value, exception, mocker):
    scraper = TJMTScraper()
    request = mocker.patch.object(scraper, "_request_with_retry", side_effect=_NoNetwork())

    with pytest.raises(exception):
        cast(Any, scraper.cjsg_download)("dano moral", paginas=1, **{filter_name: value})

    request.assert_not_called()


def test_accepts_empty_filter_values():
    request = _RequestRecorder([_page([], acordaos=0)])

    vazios = {"relator": "", "orgao_julgador": "", "tipo_processo": "", "classe": ""}
    pages = _baixar(_inp("dano moral", paginas=range(1, 2), **vazios), request)

    assert pages[0]["value"]["resultados"] == []


@pytest.mark.parametrize("count", [True, False])
def test_rejects_boolean_count(count):
    request = _RequestRecorder([_page([], acordaos=count)])

    with pytest.raises(TJMTResponseError, match="countAcordaoDocumento válido"):
        _baixar(_inp("dano moral", paginas=range(1, 2)), request)


def test_paginas_none_para_no_teto_de_resultados_e_avisa(mocker):
    """Com ``auto_chunk=False`` e mais de 10.000 resultados, baixa só as páginas que a API responde e avisa."""
    mocker.patch("time.sleep")
    request = _RequestRecorder(_paginas(100, acordaos=176269, por_pagina=100))

    with pytest.warns(UserWarning, match=r"TJMT: a busca tem 1763 páginas, e o portal só entrega as 100 primeiras"):
        pages = _baixar(_inp("dano moral", auto_chunk=False, tamanho_pagina=100), request)

    indices = [call[2]["params"]["indicePagina"] for call in request.calls]
    assert indices == list(range(100))
    assert len(pages) == 100


def test_paginas_none_no_teto_exato_nao_avisa(mocker):
    """Exatamente 10.000 resultados cabem no teto: baixa tudo, sem aviso."""
    mocker.patch("time.sleep")
    request = _RequestRecorder(_paginas(100, acordaos=MAX_RESULTS, por_pagina=100))

    pages = _baixar(_inp("dano moral", tamanho_pagina=100), request)

    assert len(pages) == 100
    assert request.calls[-1][2]["params"]["indicePagina"] == 99


@pytest.mark.parametrize(
    ("tamanho", "paginas", "ultima"),
    [(10, [1001], 1000), (100, range(100, 102), 100), (3000, range(1, 5), 3)],
)
def test_pagina_alem_do_teto_falha_antes_da_rede(tamanho, paginas, ultima):
    mensagem = rf"TJMT: o portal só entrega as {ultima} primeiras páginas .* foi pedida a página {max(paginas)}\b"
    with pytest.raises(ValueError, match=mensagem):
        _baixar(_inp("dano moral", paginas=paginas, tamanho_pagina=tamanho), _NoNetwork())


def test_ultima_pagina_dentro_do_teto_e_baixada(mocker):
    mocker.patch("time.sleep")
    request = _RequestRecorder(_paginas(1000, acordaos=176269))

    _baixar(_inp("dano moral", paginas=[1000], tamanho_pagina=10), request)

    assert [call[2]["params"]["indicePagina"] for call in request.calls] == [999]


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"tamanho_pagina": MAX_RESULTS + 1}, "10000"),
        ({"paginas": [1001]}, "1000 primeiras páginas"),
        # Página 0, negativa ou seleção vazia: recusadas pelo ``PaginasMixin``.
        ({"paginas": 0}, "paginas"),
        ({"paginas": -1}, "paginas"),
        ({"paginas": [0]}, "paginas"),
        ({"paginas": [-1]}, "paginas"),
        ({"paginas": []}, "paginas"),
        # ``bool`` herda de ``int``, mas não é tamanho de página (refs #503).
        ({"tamanho_pagina": True}, "não bool"),
        ({"tamanho_pagina": np.True_}, "não bool"),
    ],
)
def test_publico_rejeita_paginacao_invalida_antes_da_rede(kwargs, match, mocker):
    scraper = TJMTScraper()
    request = mocker.patch.object(scraper, "_request_with_retry", side_effect=_NoNetwork())

    with pytest.raises(ValueError, match=match):
        scraper.cjsg("dano moral", **{"paginas": 1, **kwargs})

    request.assert_not_called()
