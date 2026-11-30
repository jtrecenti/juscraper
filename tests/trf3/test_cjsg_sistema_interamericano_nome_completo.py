"""O nome completo de um caso do "Sistema Interamericano" vale mesmo quando é trecho de outro.

O dropdown capturado não tem um caso cujo nome contenha o de outro; o teste
acrescenta ao formulário real da aba de acórdãos uma opção que contém o nome
inteiro do caso Herzog (ID 3), como seria uma supervisão de cumprimento do
mesmo caso.
"""

from __future__ import annotations

import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.courts.trf3.cjsg_download import BASES, INDEX_URL, SEARCH_URL
from tests.trf3._cjsg_mock import FIRST_PAGE_URL, HTML, REDIRECT_LOCATION, corpo_busca, sample

OPCAO_HERZOG = '<option value="3" >CORTE  IDH - CASO HERZOG E OUTROS VS. BRASIL </option>'
OPCAO_QUE_CONTEM_HERZOG = (
    '<option value="99" >CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL - SUPERVISÃO DE CUMPRIMENTO</option>'
)


def _formulario_com_opcao_que_contem_outra() -> str:
    html = sample("index_acordaos.html").decode("utf-8")
    assert html.count(OPCAO_HERZOG) == 1
    return html.replace(OPCAO_HERZOG, OPCAO_HERZOG + OPCAO_QUE_CONTEM_HERZOG)


@responses.activate(registry=OrderedRegistry)
def test_nome_completo_escolhe_a_opcao_exata_e_nao_a_que_o_contem(mocker) -> None:
    """``"CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL"`` vai como ``tema=3``, sem erro de ambiguidade."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        INDEX_URL.format(indice=BASES["acordaos"][0]),
        body=_formulario_com_opcao_que_contem_outra(),
        content_type=HTML,
    )
    responses.add(
        responses.POST,
        SEARCH_URL,
        status=302,
        headers={"Location": REDIRECT_LOCATION},
        match=[urlencoded_params_matcher(corpo_busca(tema="3"), allow_blank=True)],
    )
    responses.add(
        responses.GET,
        FIRST_PAGE_URL,
        body=sample("no_results.html"),
        content_type=HTML,
        match=[query_param_matcher({"np": "0"})],
    )

    df = jus.scraper("trf3").cjsg(paginas=1, sistema_interamericano="CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL")

    assert df.empty
    assert len(responses.calls) == 3
