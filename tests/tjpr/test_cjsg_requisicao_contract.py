"""TJPR: o que vai em cada requisição do cjsg e o que as mensagens dizem.

Escritos a partir dos sobreviventes do teste de mutação (``scripts/mutacao.py tj-sul-sudeste``). Os matchers de
``tests/tjpr/_helpers.py`` montam o corpo esperado com o próprio ``build_cjsg_form_body`` e não conferem cabeçalhos,
prazo, nem o ``criterio`` da ementa completa; aqui eles vão literais.
"""
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjpr.download import (
    SEARCH_URL,
    VISUALIZAR_URL,
    _contagem,
    build_cjsg_form_body,
    corpo_latin1,
)
from juscraper.courts.tjpr.exceptions import EmentaPendenteWarning
from juscraper.courts.tjpr.parse import ajustar_tabela_gravada, cjsg_parse
from juscraper.courts.tjpr.schemas import InputCJSGTJPR
from tests._helpers import load_sample, timeout_enviado, trocar_todas, urls_enviadas
from tests.tjpr._helpers import BASE_URL, add_ementa_completa, add_home, add_search_page

URL_DA_BUSCA = f"{SEARCH_URL}?actionType=pesquisar"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36 Edg/135.0.0.0"
)
# Os 33 campos do formulário de busca, com a busca só pelo termo, na página 3.
CORPO_DA_PAGINA_3 = {
    "usuarioCienteSegredoJustica": "false",
    "segredoJustica": "pesquisar com",
    "id": "",
    "chave": "",
    "dataJulgamentoInicio": "",
    "dataJulgamentoFim": "",
    "dataPublicacaoInicio": "",
    "dataPublicacaoFim": "",
    "processo": "",
    "acordao": "",
    "idComarca": "",
    "idRelator": "",
    "idOrgaoJulgador": "",
    "idClasseProcessual": "",
    "idAssunto": "",
    "pageVoltar": "2",
    "idLocalPesquisa": "1",
    "ambito": "-1",
    "descricaoAssunto": "",
    "descricaoClasseProcessual": "",
    "nomeComarca": "",
    "nomeOrgaoJulgador": "",
    "nomeRelator": "",
    "idTipoDecisaoAcordao": "",
    "idTipoDecisaoMonocratica": "",
    "idTipoDecisaoDuvidaCompetencia": "",
    "criterioPesquisa": "dano moral",
    "pesquisaLivre": "",
    "pageSize": "50",
    "pageNumber": "3",
    "sortColumn": "processo_sDataJulgamento",
    "sortOrder": "DESC",
    "page": "2",
    "iniciar": "Pesquisar",
}


def _criterios_das_ementas_completas() -> set[tuple[str, str]]:
    """``(actionType, criterio)`` dos GETs a ``visualizarDecisao.do``."""
    criterios = set()
    for url in urls_enviadas():
        if url.startswith(VISUALIZAR_URL):
            consulta = parse_qs(urlsplit(url).query, keep_blank_values=True)
            criterios.add((consulta["actionType"][0], consulta["criterio"][0]))
    return criterios


# --- corpo da busca ---


def test_corpo_da_busca_literal():
    assert build_cjsg_form_body(InputCJSGTJPR(pesquisa="dano moral"), page=3) == CORPO_DA_PAGINA_3


def test_corpo_da_busca_vai_na_pagina_1_por_padrao():
    corpo = build_cjsg_form_body(InputCJSGTJPR(pesquisa="dano moral"))

    assert (corpo["pageNumber"], corpo["page"], corpo["pageVoltar"]) == ("1", "0", "0")


def test_corpo_da_busca_com_as_datas():
    inp = InputCJSGTJPR(
        pesquisa="dano moral",
        data_julgamento_inicio="01/02/2024",
        data_julgamento_fim="29/02/2024",
        data_publicacao_inicio="01/03/2024",
        data_publicacao_fim="31/03/2024",
    )

    corpo = build_cjsg_form_body(inp, page=3)

    assert corpo == {
        **CORPO_DA_PAGINA_3,
        "dataJulgamentoInicio": "01/02/2024",
        "dataJulgamentoFim": "29/02/2024",
        "dataPublicacaoInicio": "01/03/2024",
        "dataPublicacaoFim": "31/03/2024",
    }


def test_corpo_latin1_troca_o_caractere_fora_do_latin1_por_interrogacao():
    """"≠" não tem correspondente no ISO-8859-1 nem na tabela de tipográficos: vai como "?"."""
    assert corpo_latin1({"criterioPesquisa": "dano ≠ moral “x”"}) == b"criterioPesquisa=dano+%3F+moral+%22x%22"


# --- cabeçalhos, prazo e critério ---


@responses.activate
def test_cjsg_cabecalhos_prazo_e_criterio_de_cada_pedido(mocker):
    """Home, busca e ementa completa: cada uma com o seu perfil HTTP e os cabeçalhos do portal.

    A busca manda o corpo em bytes: sem o ``content-type`` explícito, o ``requests`` não o declara.
    A ementa completa leva o termo buscado em ``criterio``, nas linhas do TJ e nas da Corte IDH.
    """
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_ementa_completa(cidh=True)

    jus.scraper("tjpr").cjsg("dano moral", paginas=1, incluir_corte_idh=True)

    home, busca, ementa = responses.calls[0].request, responses.calls[1].request, responses.calls[2].request
    assert (home.method, home.url) == ("GET", BASE_URL)
    assert (busca.method, busca.url) == ("POST", URL_DA_BUSCA)
    assert ementa.method == "GET"
    assert str(ementa.url).startswith(VISUALIZAR_URL)
    assert [timeout_enviado(pedido) for pedido in (home, busca, ementa)] == [60, 60, 30]
    for pedido in (home, busca, ementa):
        assert pedido.headers["User-Agent"] == USER_AGENT
    assert {chave: busca.headers[chave] for chave in (
        "accept-language", "cache-control", "content-type", "origin", "pragma", "referer"
    )} == {
        "accept-language": "pt-BR,pt;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6",
        "cache-control": "no-cache",
        "content-type": "application/x-www-form-urlencoded",
        "origin": "https://portal.tjpr.jus.br",
        "pragma": "no-cache",
        "referer": URL_DA_BUSCA,
    }
    assert ementa.headers["x-requested-with"] == "XMLHttpRequest"
    assert ementa.headers["x-prototype-version"] == "1.5.1.1"
    assert ementa.headers["referer"] == URL_DA_BUSCA
    assert _criterios_das_ementas_completas() == {
        ("exibirTextoCompleto", "dano moral"),
        ("exibirTextoCompletoCidh", "dano moral"),
    }


@responses.activate
def test_cjsg_parse_do_raspador_repassa_o_criterio():
    add_ementa_completa()

    jus.scraper("tjpr").cjsg_parse([load_sample("tjpr", "cjsg/results_normal_page_01.html")], "dano moral")

    assert _criterios_das_ementas_completas() == {("exibirTextoCompleto", "dano moral")}


@responses.activate
def test_cjsg_politica_do_raspador_chega_ao_pedido(mocker):
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/single_page.html")

    jus.scraper("tjpr", politica={"cjsg": {"timeout": 77}}).cjsg_download("dano moral", paginas=1)

    assert [timeout_enviado(chamada.request) for chamada in responses.calls] == [77, 77]


# --- espera entre páginas ---


@responses.activate
def test_cjsg_espera_o_sleep_time_default_entre_as_paginas(mocker):
    dormir = mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_search_page("dano moral", 2, "cjsg/results_normal_page_02.html")

    jus.scraper("tjpr").cjsg_download("dano moral", paginas=[1, 2])

    assert dormir.call_count == 1
    assert 0.5 < dormir.call_args.args[0] <= 1.0


@responses.activate
def test_cjsg_sleep_time_zero_nao_espera(mocker):
    dormir = mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_search_page("dano moral", 2, "cjsg/results_normal_page_02.html")

    jus.scraper("tjpr", sleep_time=0).cjsg_download("dano moral", paginas=[1, 2])

    dormir.assert_not_called()


# --- mensagens ---


@responses.activate
def test_cjsg_coleta_parcial_diz_o_tribunal_as_baixadas_e_o_aviso_das_ementas_truncadas(mocker):
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_search_page("dano moral", 2, body=requests.ReadTimeout("prazo estourado"))

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpr").cjsg_download("dano moral", paginas=[1, 2])

    mensagem = str(info.value)
    assert mensagem.startswith("TJPR cjsg: a página 2 falhou (ReadTimeout('prazo estourado')), e a busca parou. ")
    assert "As 1 página(s) baixadas antes" in mensagem
    assert mensagem.endswith(
        " No parcial, as ementas longas vêm truncadas em \"Leia mais..\": o portal acabou de falhar, "
        "e a ementa completa custaria uma requisição por linha."
    )


@responses.activate
def test_cjsg_pagina_que_nao_e_a_de_resultados_traz_a_url(mocker):
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/pagina_intranet.html")

    with pytest.raises(PaginaInesperadaError) as info:
        jus.scraper("tjpr").cjsg("dano moral", paginas=1)

    assert info.value.url == URL_DA_BUSCA


def test_contagem_menor_que_as_linhas_da_pagina_levanta():
    """Sample com a contagem trocada por 3: a página traz 50 linhas, e a contagem não pode ser menor."""
    html = trocar_todas(
        load_sample("tjpr", "cjsg/results_normal_page_01.html"), "410614 registro(s)", "3 registro(s)"
    )

    with pytest.raises(ValueError, match=r"^TJPR: a página lida traz 50 resultado\(s\), mas a contagem diz 3"):
        _contagem(html)


@pytest.mark.parametrize(
    ("href", "no_link"),
    [
        pytest.param(' href="javascript:void(0)"', "'javascript:void(0)'", id="sem_pageNumber"),
        pytest.param("", "''", id="sem_href"),
    ],
)
def test_link_de_ultima_pagina_sem_numero_levanta_com_o_link(href, no_link):
    """Sample com o href do "Última Página" trocado: o erro diz o tribunal e o link lido."""
    html = load_sample("tjpr", "cjsg/results_normal_page_01.html")
    inicio = html.index('<a class="arrowLastOn"')
    fim = html.index(">", inicio)
    ancora = html[inicio:fim]
    original = ancora[ancora.index(" href="):]
    html = trocar_todas(html, original, href)

    with pytest.raises(ValueError, match=r"^TJPR: link de última página ") as info:
        _contagem(html)

    assert str(info.value) == (
        f"TJPR: link de última página {no_link} sem número de página válido (inteiro >= 1): ''"
    )


def test_parse_conta_as_ementas_pendentes():
    """Sample real da busca sem termo: uma linha traz o aviso de ementa não liberada."""
    with pytest.warns(EmentaPendenteWarning) as avisos:
        cjsg_parse([load_sample("tjpr", "cjsg/results_sem_termo.html")])

    assert str(avisos[0].message).startswith("TJPR: 1 de 40 decisão(ões) sem ementa liberada pelo portal")


def test_parse_segue_depois_da_pagina_sem_tabela():
    """Página sem resultados antes de uma com resultados: a segunda não se perde."""
    df = cjsg_parse([load_sample("tjpr", "cjsg/no_results.html"), load_sample("tjpr", "cjsg/single_page.html")])

    assert len(df) == 5


def test_tabela_gravada_sem_corte_idh_recusa_incluir_corte_idh():
    """A mensagem diz como coletar as linhas da Corte IDH."""
    tabela = cjsg_parse([load_sample("tjpr", "cjsg/single_page.html")])

    with pytest.raises(ValueError, match=r"^TJPR: a pasta de retomada") as info:
        ajustar_tabela_gravada(tabela, incluir_corte_idh=True)

    assert str(info.value) == (
        "TJPR: a pasta de retomada foi coletada sem as linhas da Corte IDH. Para tê-las, colete em outra "
        "pasta com cjsg(..., incluir_corte_idh=True)."
    )


@pytest.mark.parametrize(("valor", "tipo"), [("sim", "str"), (1, "int")])
def test_incluir_corte_idh_nao_bool_diz_o_tipo_recebido(valor, tipo):
    with pytest.raises(TypeError, match=rf"^incluir_corte_idh deve ser bool, recebeu {tipo}\.$"):
        jus.scraper("tjpr").cjsg_parse([], incluir_corte_idh=valor)


def test_cjsg_download_recusa_incluir_corte_idh_e_diz_o_metodo():
    with pytest.raises(TypeError, match=r"^TJPRScraper\.cjsg_download\(\) não usa incluir_corte_idh: as páginas "):
        jus.scraper("tjpr").cjsg_download("dano moral", paginas=1, incluir_corte_idh=True)


def test_cpopg_e_cposg_nao_implementados_nomeiam_o_tribunal():
    tjpr = jus.scraper("tjpr")

    with pytest.raises(NotImplementedError, match="para TJPR"):
        tjpr.cpopg("0000000-00.2026.8.16.0001")
    with pytest.raises(NotImplementedError, match="para TJPR"):
        tjpr.cposg("0000000-00.2026.8.16.0001")
