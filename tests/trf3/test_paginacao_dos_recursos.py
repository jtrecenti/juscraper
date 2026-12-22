"""Conferência das páginas dos recursos, da busca e do PDF na camada HTTP do TRF3.

Os testes chamam as funções de :mod:`juscraper.courts._pje_api.download` com a aplicação do TRF3 com um
``request_fn`` que faz o ``GET`` pelo ``requests`` (interceptado pelo
``responses``), sem o retry do raspador. O ``cpopg`` transforma toda exceção do
processo em ``motivo_falha``; aqui o que se confere é a exceção que a camada
HTTP levanta e o contexto que ela leva (``tribunal``, ``etapa``, ``pagina`` e
``url`` de :class:`~juscraper.core.exceptions.PaginaInesperadaError`), que diz
a quem a recebe qual recurso e qual página falharam.
"""

from __future__ import annotations

from typing import Any

import pytest
import requests
import responses
from responses import matchers

from juscraper.core.download import RespostaSemPdfError
from juscraper.core.exceptions import BotChallengeBlockedError, InvalidJSONResponseError, PaginaInesperadaError
from juscraper.courts._pje_api.download import (
    baixar_documento,
    baixar_processo,
    baixar_recurso_paginado,
    busca_url,
    buscar_processo,
    documento_download_url,
    recurso_url,
)
from juscraper.courts.trf3.download import APLICACAO_1G, BASE_URL_1G
from tests._helpers import load_sample_bytes
from tests.trf3._api import carregar, id_processo_do_cenario, numero_do_cenario, paginas_do_cenario

# O cenário ``paginado`` tem 5 páginas reais de movimentações (70 itens, 15 por página).
ID_PROCESSO = id_processo_do_cenario("cpopg", "paginado")
URL_MOVIMENTACOES = recurso_url(BASE_URL_1G, ID_PROCESSO, "movimentacoes")


def _request_fn(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    **_opcoes: object,
) -> requests.Response:
    """O ``GET`` sem retry nem guarda do Akamai, como o ``_request_with_retry`` o faria."""
    return requests.request(method, url, params=params, headers=headers, timeout=5)


def _servir(paginas: list[dict[str, Any]]) -> None:
    for indice, envelope in enumerate(paginas):
        responses.add(
            responses.GET,
            URL_MOVIMENTACOES,
            json=envelope,
            match=[matchers.query_param_matcher({"page": str(indice)})],
        )


def _erro_das_movimentacoes(paginas: list[dict[str, Any]]) -> PaginaInesperadaError:
    _servir(paginas)
    with pytest.raises(PaginaInesperadaError) as exc_info:
        baixar_recurso_paginado(_request_fn, APLICACAO_1G, ID_PROCESSO, "movimentacoes")
    return exc_info.value


@pytest.mark.parametrize(
    ("chave", "valor"),
    [("size", None), ("size", 0), ("last", None)],
    ids=["sem_size", "size_zero", "sem_last"],
)
@responses.activate
def test_page_info_sem_size_ou_last_levanta_na_contagem(chave: str, valor: int | None) -> None:
    """``size`` ausente ou ``0`` e ``last`` ausente levantam ``PaginaInesperadaError``, não erro de conta.

    Sem ``size`` não há como dividir a contagem em páginas; com ``size`` 0, a
    divisão daria ``ZeroDivisionError``. O erro diz que a falha é na contagem
    e de qual recurso.
    """
    paginas = paginas_do_cenario("cpopg", "paginado", "movimentacoes")
    if valor is None:
        del paginas[0]["pageInfo"][chave]
    else:
        paginas[0]["pageInfo"][chave] = valor

    erro = _erro_das_movimentacoes(paginas)

    assert (erro.tribunal, erro.etapa, erro.url) == ("TRF3", "contagem", URL_MOVIMENTACOES)


@responses.activate
def test_last_diferente_da_contagem_levanta_com_o_tribunal() -> None:
    """``last`` que não bate com ``count``/``size`` levanta na contagem, com a sigla do tribunal."""
    paginas = paginas_do_cenario("cpopg", "paginado", "movimentacoes")
    paginas[0]["pageInfo"]["last"] = 4

    erro = _erro_das_movimentacoes(paginas)

    assert (erro.tribunal, erro.etapa) == ("TRF3", "contagem")


@responses.activate
def test_primeira_pagina_incompleta_de_recurso_com_varias_paginas_levanta() -> None:
    """Com mais de uma página, a primeira tem de trazer ``size`` itens.

    Uma primeira página de 10 itens com ``size`` 15 quer dizer que a API mudou
    o tamanho da página: a conta de 5 páginas de 15 perderia ou repetiria
    movimentações sem erro.
    """
    paginas = paginas_do_cenario("cpopg", "paginado", "movimentacoes")
    paginas[0]["result"] = paginas[0]["result"][:10]

    erro = _erro_das_movimentacoes(paginas)

    assert (erro.tribunal, erro.pagina, erro.url) == ("TRF3", 1, URL_MOVIMENTACOES)


@responses.activate
def test_primeira_pagina_vazia_com_contagem_positiva_levanta() -> None:
    """Recurso de página única com ``count`` positivo e ``result`` vazio não vira lista vazia."""
    envelope = carregar("cpopg", "paginado_poloAtivo_page_0.json")
    assert envelope["pageInfo"]["count"] == 3
    envelope["result"] = []
    url = recurso_url(BASE_URL_1G, ID_PROCESSO, "poloAtivo")
    responses.add(responses.GET, url, json=envelope, match=[matchers.query_param_matcher({"page": "0"})])

    with pytest.raises(PaginaInesperadaError) as exc_info:
        baixar_recurso_paginado(_request_fn, APLICACAO_1G, ID_PROCESSO, "poloAtivo")

    assert (exc_info.value.pagina, exc_info.value.url) == (1, url)


@responses.activate
def test_ultima_pagina_vazia_dentro_do_total_levanta_com_o_numero_dela() -> None:
    """A 5ª e última página sem itens, com 70 movimentações contadas, levanta e aponta a página 5."""
    paginas = paginas_do_cenario("cpopg", "paginado", "movimentacoes")
    paginas[4]["result"] = []

    erro = _erro_das_movimentacoes(paginas)

    assert (erro.tribunal, erro.etapa, erro.pagina, erro.url) == ("TRF3", "paginação", 5, URL_MOVIMENTACOES)


@responses.activate
def test_segunda_pagina_que_repete_a_primeira_levanta() -> None:
    """A API que ignora ``page=1`` e devolve a primeira página de novo não duplica movimentações."""
    paginas = paginas_do_cenario("cpopg", "paginado", "movimentacoes")
    paginas[1] = paginas[0]

    erro = _erro_das_movimentacoes(paginas)

    assert (erro.pagina, erro.url) == (2, URL_MOVIMENTACOES)


@responses.activate
def test_busca_sem_lista_de_processos_levanta_na_etapa_da_busca() -> None:
    """Envelope ``ok`` da busca sem ``result`` levanta antes de qualquer requisição de detalhe."""
    busca = carregar("cpopg", "paginado_busca.json")
    del busca["result"]
    responses.add(responses.GET, busca_url(BASE_URL_1G), json=busca)

    with pytest.raises(PaginaInesperadaError) as exc_info:
        baixar_processo(_request_fn, APLICACAO_1G, numero_do_cenario("cpopg", "paginado"))

    assert (exc_info.value.tribunal, exc_info.value.etapa) == ("TRF3", "busca")
    assert len(responses.calls) == 1


@responses.activate
def test_resposta_json_que_nao_e_objeto_levanta_json_invalido() -> None:
    """A API que responde uma lista no lugar do envelope levanta ``InvalidJSONResponseError``."""
    responses.add(responses.GET, busca_url(BASE_URL_1G), json=[])

    with pytest.raises(InvalidJSONResponseError):
        baixar_processo(_request_fn, APLICACAO_1G, numero_do_cenario("cpopg", "paginado"))


@responses.activate
def test_documento_conferido_pelo_corpo_e_nao_pelo_content_type() -> None:
    """O PDF sem ``Content-Type`` passa; o HTML com ``Content-Type`` de PDF levanta a base comum, ``nao_pdf``."""
    id_documento = carregar("cpopg", "paginado_documentos_page_0.json")["result"][0]["id"]
    url = documento_download_url(BASE_URL_1G, id_documento)
    pdf = load_sample_bytes("trf3", "cpopg_pecas/documento.pdf")
    responses.add(responses.GET, url, body=pdf, content_type=None)
    responses.add(responses.GET, url, body=b"<html>erro</html>", content_type="application/pdf")

    assert baixar_documento(_request_fn, APLICACAO_1G, id_documento, ID_PROCESSO) == pdf
    with pytest.raises(RespostaSemPdfError, match=r"sem PDF \('<html>erro</html>'\)") as erro:
        baixar_documento(_request_fn, APLICACAO_1G, id_documento, ID_PROCESSO)
    assert erro.value.motivo == "nao_pdf"


def _request_fn_com_guarda(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    on_response: Any = None,
    **_opcoes: object,
) -> requests.Response:
    """O ``GET`` de :func:`_request_fn`, passando a resposta pela guarda anti-bot, como o ``_request_with_retry``."""
    resp = _request_fn(method, url, params=params, headers=headers)
    if on_response is not None:
        on_response(resp)
    return resp


@responses.activate
def test_busca_manda_a_tela_de_origem_e_o_referer() -> None:
    """A busca vai com ``x-pagina-origem`` e ``Referer`` da tela inicial, como a aplicação Angular manda."""
    numero = numero_do_cenario("cpopg", "paginado")
    responses.add(
        responses.GET,
        busca_url(BASE_URL_1G),
        json=carregar("cpopg", "paginado_busca.json"),
        match=[matchers.header_matcher({"x-pagina-origem": f"{BASE_URL_1G}/", "Referer": f"{BASE_URL_1G}/"})],
    )
    assert buscar_processo(_request_fn, APLICACAO_1G, numero)["result"][0]["numeroProcesso"] == numero


@responses.activate
def test_desafio_do_cloudflare_levanta_bloqueio_com_o_tribunal_e_a_url() -> None:
    """``cf-mitigated: challenge`` na busca ou no PDF levanta o bloqueio com o tribunal e a URL pedida."""
    id_documento = carregar("cpopg", "paginado_documentos_page_0.json")["result"][0]["id"]
    url_pdf = documento_download_url(BASE_URL_1G, id_documento)
    for url in (busca_url(BASE_URL_1G), url_pdf):
        responses.add(
            responses.GET, url, body=b"<html>Just a moment...</html>", status=503, headers={"cf-mitigated": "challenge"}
        )

    with pytest.raises(BotChallengeBlockedError) as na_busca:
        buscar_processo(_request_fn_com_guarda, APLICACAO_1G, numero_do_cenario("cpopg", "paginado"))
    assert na_busca.value.tribunal == "TRF3"
    assert na_busca.value.url.startswith(busca_url(BASE_URL_1G) + "?")

    with pytest.raises(BotChallengeBlockedError) as no_pdf:
        baixar_documento(_request_fn_com_guarda, APLICACAO_1G, id_documento, ID_PROCESSO)
    assert (no_pdf.value.tribunal, no_pdf.value.url) == ("TRF3", url_pdf)
