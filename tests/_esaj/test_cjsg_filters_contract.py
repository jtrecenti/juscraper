"""Os cinco portais eSAJ puros recebem o mesmo formulário e selecionam a aba de monocráticas."""
from typing import TypedDict

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher, urlencoded_params_matcher

import juscraper as jus
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises, corpo_form_enviado, load_sample_bytes
from tests.fixtures.capture._util import make_esaj_body

PORTAIS = {
    "tjac": "https://esaj.tjac.jus.br/cjsg",
    "tjal": "https://www2.tjal.jus.br/cjsg",
    "tjam": "https://consultasaj.tjam.jus.br/cjsg",
    "tjce": "https://esaj.tjce.jus.br/cjsg",
    "tjms": "https://esaj.tjms.jus.br/cjsg",
}

_ALL_FILTERS = {
    "ementa": "responsabilidade",
    "numero_recurso": "1000123-45.2023.8.26.0100",
    "classe": "cls-value",
    "assunto": "subj-value",
    "orgao_julgador": "og-value",
    "data_julgamento_inicio": "01/01/2024",
    "data_julgamento_fim": "31/03/2024",
    "data_publicacao_inicio": "01/02/2024",
    "data_publicacao_fim": "29/02/2024",
    "origem": "R",
    "tipo_decisao": "monocratica",
}

# Ids reais de comarca, os mesmos dos testes ao vivo (`comarca` das classes
# de integração do cjsg; TJSP: Brodowski), conferidos em 17/12/2026 (#1098).
COMARCAS = {"tjac": 2, "tjal": 3, "tjam": 1, "tjce": 2, "tjms": 2, "tjsp": 94}


@pytest.mark.parametrize("sigla", PORTAIS)
@responses.activate
def test_cjsg_all_filters_land_in_post_body(sigla, tmp_path, mocker):
    base = PORTAIS[sigla]
    vazio = load_sample_bytes(sigla, "cjsg/no_results.html")
    mocker.patch("time.sleep")
    filtros = {**_ALL_FILTERS, "comarca": str(COMARCAS[sigla])}
    expected_body = make_esaj_body(pesquisa="dano moral", **filtros)
    responses.add(
        responses.POST,
        f"{base}/resultadoCompleta.do",
        body=vazio,
        status=200,
        content_type="text/html; charset=latin-1",
        match=[urlencoded_params_matcher(expected_body, allow_blank=True)],
    )
    responses.add(
        responses.GET,
        f"{base}/trocaDePagina.do",
        body=vazio,
        status=200,
        content_type="text/html; charset=latin-1",
        match=[query_param_matcher({"tipoDeDecisao": "D", "pagina": "1"})],
    )

    df = jus.scraper(sigla, download_path=str(tmp_path)).cjsg(
        "dano moral", paginas=1, **filtros,
    )
    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize("sigla", [*PORTAIS, "tjsp"])
@responses.activate
def test_comarca_vai_no_campo_indexado_que_o_portal_filtra(sigla):
    """A comarca vai em ``dados.comarcas[0].cdComarca``, e não em ``cdComarca`` (#1098).

    ``cdComarca`` é a caixa de digitação do formulário, que o servidor ignora:
    com ela só, a busca devolvia o estado inteiro. O dicionário é literal,
    sem o builder do raspador, para o contrato conferir o nome do campo.
    """
    base = PORTAIS.get(sigla, "https://esaj.tjsp.jus.br/cjsg")
    vazio = load_sample_bytes(sigla, "cjsg/no_results.html")
    responses.add(responses.POST, f"{base}/resultadoCompleta.do", body=vazio)
    responses.add(responses.GET, f"{base}/trocaDePagina.do", body=vazio)

    jus.scraper(sigla, sleep_time=0).cjsg("dano moral", comarca=COMARCAS[sigla], paginas=1)

    (pedido,) = [corpo_form_enviado(c.request) for c in responses.calls if c.request.method == "POST"]
    assert pedido["dados.comarcas[0].cdComarca"] == str(COMARCAS[sigla])
    assert pedido["cdComarca"] == ""


@pytest.mark.parametrize("sigla", [*PORTAIS, "tjsp"])
@responses.activate
def test_sem_comarca_o_campo_indexado_nao_vai(sigla):
    base = PORTAIS.get(sigla, "https://esaj.tjsp.jus.br/cjsg")
    vazio = load_sample_bytes(sigla, "cjsg/no_results.html")
    responses.add(responses.POST, f"{base}/resultadoCompleta.do", body=vazio)
    responses.add(responses.GET, f"{base}/trocaDePagina.do", body=vazio)

    jus.scraper(sigla, sleep_time=0).cjsg("dano moral", paginas=1)

    (pedido,) = [corpo_form_enviado(c.request) for c in responses.calls if c.request.method == "POST"]
    assert not [campo for campo in pedido if campo.startswith("dados.comarcas")]


class _Janela(TypedDict):
    data_julgamento_inicio: str
    data_julgamento_fim: str


_JANELA_LONGA: _Janela = {"data_julgamento_inicio": "01/01/2022", "data_julgamento_fim": "31/12/2024"}


@responses.activate
def test_janela_longa_preserva_publicacao_e_origem_em_cada_pedido():
    base = PORTAIS["tjac"]
    responses.add(responses.POST, f"{base}/resultadoCompleta.do", body=b"")
    responses.add(responses.GET, f"{base}/trocaDePagina.do", body=load_sample_bytes("tjac", "cjsg/single_page.html"))
    with pytest.warns(UserWarning, match="2 de 3 linhas têm data_julgamento fora do intervalo"):
        df = jus.scraper("tjac", sleep_time=0).cjsg(
            "dano moral", **_JANELA_LONGA,
            data_publicacao_inicio="01/03/2023", data_publicacao_fim="30/06/2023", origem="R",
        )
    pedidos = [corpo_form_enviado(c.request) for c in responses.calls if c.request.method == "POST"]
    assert len(pedidos) == 3
    assert len(df) == 3  # As três janelas devolveram os mesmos três acórdãos.
    for pedido in pedidos:
        assert pedido["dados.buscaInteiroTeor"] == "dano moral"
        assert pedido["dados.dtPublicacaoInicio"] == "01/03/2023"
        assert pedido["dados.dtPublicacaoFim"] == "30/06/2023"
        assert pedido["dados.origensSelecionadas"] == "R"


@pytest.mark.parametrize(("sigla", "metodo"), [("tjac", "cjsg"), ("tjsp", "cjpg")])
@pytest.mark.parametrize("janela", [_JANELA_LONGA, {}, {"auto_chunk": False}])
@responses.activate
def test_aliases_recusados_antes_da_primeira_janela(sigla, metodo, janela):
    assert_unknown_kwarg_raises(
        getattr(jus.scraper(sigla), metodo), ALIASES_REMOVIDOS, "dano moral", valor="01/01/2023",
        rotulo=f"{sigla.upper()}Scraper.{metodo}()", **janela,
    )
    assert not responses.calls


@pytest.mark.parametrize("extra", [{}, {"unknown_filter": "invalid"}])
@responses.activate
def test_filtro_invalido_na_janela_longa_preserva_erros_do_schema(extra):
    with pytest.raises(ValidationError) as erro:
        jus.scraper("tjac").cjsg("dano moral", **_JANELA_LONGA, origem="invalid", **extra)
    tipos = {e["type"] for e in erro.value.errors()}
    assert tipos == ({"literal_error", "extra_forbidden"} if extra else {"literal_error"})
    assert not responses.calls
