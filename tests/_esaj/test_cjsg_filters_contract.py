"""Os cinco portais eSAJ puros recebem o mesmo formulário e selecionam a aba de monocráticas."""
from typing import Any, TypedDict

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher, urlencoded_params_matcher

import juscraper as jus
from tests._helpers import (
    ALIASES_REMOVIDOS,
    assert_unknown_kwarg_raises,
    chamadas_para,
    corpo_form_enviado,
    load_sample_bytes,
)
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

# Ids reais de comarca (dois), do popup de comarca do cjsg, os mesmos dos testes
# ao vivo (`comarcas` das classes de integração do cjsg; TJSP: Brodowski e
# Adamantina), conferidos em 17 e 18/12/2026 (#1098). A segunda do TJAL é
# provisória, como os relatores dele (#1130).
COMARCAS = {
    "tjac": ("2", "14"),
    "tjal": ("3", "TJAL4"),  # a conferir, como os relatores
    "tjam": ("1", "30"),
    "tjce": ("2", "1"),
    "tjms": ("2", "8"),
    "tjsp": ("94", "1"),
}

# Ids reais de relator (dois) e de juiz prolator (um), de listar_relatores() e
# listar_juizes_prolatores(), os mesmos dos testes ao vivo (`relatores` e
# `juiz_prolator` das classes de integração do cjsg), conferidos em 17/12/2026.
# Os compostos ("880-1070") são listas de cdAgente que o servidor lê como OU.
RELATORES = {
    "tjac": ("2218", "2132"),
    "tjal": ("TJAL1", "TJAL2"),  # a conferir: o portal do TJAL ficou fora do ar em 17 e 18/12/2026
    "tjam": ("21348", "131"),
    "tjce": ("880-1070", "39-1473"),
    "tjms": ("72", "21292-213"),
    "tjsp": ("14563", "10145"),
}
JUIZES_PROLATORES = {
    "tjac": "1052",
    "tjal": "TJAL3",  # a conferir, como os relatores
    "tjam": "10718",
    "tjce": "1182",
    "tjms": "10672",
    "tjsp": "16575",
}


@pytest.mark.parametrize("sigla", PORTAIS)
@responses.activate
def test_cjsg_all_filters_land_in_post_body(sigla, tmp_path, mocker):
    base = PORTAIS[sigla]
    vazio = load_sample_bytes(sigla, "cjsg/no_results.html")
    mocker.patch("time.sleep")
    filtros: dict[str, Any] = dict(_ALL_FILTERS)
    expected_body = make_esaj_body(
        pesquisa="dano moral", **filtros, comarca=COMARCAS[sigla],
        relator=RELATORES[sigla], juiz_prolator=(JUIZES_PROLATORES[sigla],),
    )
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
        "dano moral", paginas=1, **filtros, comarca=list(COMARCAS[sigla]),
        relator=list(RELATORES[sigla]), juiz_prolator=JUIZES_PROLATORES[sigla],
    )
    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize("n_comarcas", [0, 1, 2])
@pytest.mark.parametrize("sigla", [*PORTAIS, "tjsp"])
@responses.activate
def test_comarca_vai_no_campo_indexado_que_o_portal_filtra(sigla, n_comarcas, tmp_path):
    """Uma comarca por item indexado, e o contador com a quantidade delas, como o navegador.

    ``dados.comarcas[<i>].cdComarca`` filtra; ``cdComarca``, a caixa de
    digitação, não (#1098). No formulário do TJSP, em 18/12/2026, o navegador
    mandou ``contadorcomarca`` ``0``, ``1`` e ``2`` com nenhuma, uma e duas
    comarcas. Ao vivo, duas comarcas somaram os dois totais no TJSP, no TJAC,
    no TJAM, no TJCE e no TJMS.
    """
    base = PORTAIS.get(sigla, "https://esaj.tjsp.jus.br/cjsg")
    vazio = load_sample_bytes(sigla, "cjsg/no_results.html")
    responses.add(responses.POST, f"{base}/resultadoCompleta.do", body=vazio)
    responses.add(responses.GET, f"{base}/trocaDePagina.do", body=vazio)
    comarcas = COMARCAS[sigla][:n_comarcas]
    # O CSV com espaço depois da vírgula vira os mesmos itens.
    filtro = {"comarca": ", ".join(comarcas)} if comarcas else {}

    jus.scraper(sigla, sleep_time=0, download_path=str(tmp_path)).cjsg("dano moral", paginas=1, **filtro)

    (pedido,) = [corpo_form_enviado(r) for r in chamadas_para("resultadoCompleta.do")]
    indexados = {campo: valor for campo, valor in pedido.items() if campo.startswith("dados.comarcas")}
    assert indexados == {f"dados.comarcas[{i}].cdComarca": id_ for i, id_ in enumerate(comarcas)}
    assert pedido["contadorcomarca"] == pedido["contadorMaiorcomarca"] == str(n_comarcas)
    assert pedido["cdComarca"] == ""


@pytest.mark.parametrize("sigla", [*PORTAIS, "tjsp"])
@responses.activate
def test_relator_e_juiz_prolator_vao_nos_campos_indexados_que_o_portal_filtra(sigla, tmp_path):
    """Uma pessoa por item indexado, com o id nos dois códigos; as caixas de digitação vão vazias.

    É o campo que o formulário monta ao escolher a pessoa no popup
    (``property="dados.agentes"`` e ``"dados.juizesProlatores"``). Ao vivo, em
    17/12/2026, no TJSP: o relator em ``dados.agentes[0].codigoTr`` levou a
    busca de 19.168 a 12 acórdãos, e dois relatores somaram os dois totais.
    """
    base = PORTAIS.get(sigla, "https://esaj.tjsp.jus.br/cjsg")
    vazio = load_sample_bytes(sigla, "cjsg/no_results.html")
    responses.add(responses.POST, f"{base}/resultadoCompleta.do", body=vazio)
    responses.add(responses.GET, f"{base}/trocaDePagina.do", body=vazio)
    (relator_1, relator_2), juiz = RELATORES[sigla], JUIZES_PROLATORES[sigla]

    # O CSV com espaço depois da vírgula vira os mesmos dois itens.
    jus.scraper(sigla, sleep_time=0, download_path=str(tmp_path)).cjsg(
        "dano moral", paginas=1, relator=f"{relator_1}, {relator_2}", juiz_prolator=juiz,
    )

    (pedido,) = [corpo_form_enviado(r) for r in chamadas_para("resultadoCompleta.do")]
    indexados = {campo: valor for campo, valor in pedido.items() if "[" in campo}
    assert indexados == {
        "dados.agentes[0].codigoCr": relator_1,
        "dados.agentes[0].codigoTr": relator_1,
        "dados.agentes[1].codigoCr": relator_2,
        "dados.agentes[1].codigoTr": relator_2,
        "dados.juizesProlatores[0].codigoJuizCr": juiz,
        "dados.juizesProlatores[0].codigoJuizTr": juiz,
    }
    caixas = ("codigoCr", "codigoTr", "nmAgente", "codigoJuizCr", "codigoJuizTr", "nmJuiz")
    assert {campo: pedido[campo] for campo in caixas} == dict.fromkeys(caixas, "")
    # Os contadores da seleção, como o navegador os manda.
    contadores = ("contadoragente", "contadorMaioragente", "contadorjuizProlator", "contadorMaiorjuizProlator")
    assert [pedido[campo] for campo in contadores] == ["2", "2", "1", "1"]


@pytest.mark.parametrize("sigla", [*PORTAIS, "tjsp"])
@responses.activate
def test_sem_pessoa_nenhum_campo_indexado_de_pessoa(sigla, tmp_path):
    base = PORTAIS.get(sigla, "https://esaj.tjsp.jus.br/cjsg")
    vazio = load_sample_bytes(sigla, "cjsg/no_results.html")
    responses.add(responses.POST, f"{base}/resultadoCompleta.do", body=vazio)
    responses.add(responses.GET, f"{base}/trocaDePagina.do", body=vazio)

    jus.scraper(sigla, sleep_time=0, download_path=str(tmp_path)).cjsg("dano moral", paginas=1)

    (pedido,) = [corpo_form_enviado(r) for r in chamadas_para("resultadoCompleta.do")]
    assert not [campo for campo in pedido if campo.startswith(("dados.agentes", "dados.juizesProlatores"))]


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
