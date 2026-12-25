"""Offline contract tests for TJPR cjsg.

TJPR's flow:

1. ``GET /jurisprudencia/`` lands ``JSESSIONID`` in the session cookie
   jar (the scraper hits this endpoint once per ``cjsg`` call, in
   ``cjsg_download``).
2. ``POST /jurisprudencia/publico/pesquisa.do?actionType=pesquisar``
   per page (``pageNumber``, 1-based, ``pageSize=50``: the portal always
   returns 50 rows, and a smaller ``pageSize`` only inflates the "Última" link).
3. One ``POST visualizarDecisao.do?actionType=visualizar`` per page, with
   the ids of the rows whose ementa is truncated with "Leia mais...".
   A ``GET ...?actionType=exibirTextoCompleto&idProcesso=...`` per row is
   only the fallback.
"""
import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import (
    BotChallengeBlockedError,
    ColetaParcialError,
    PaginaInesperadaError,
    RetryExhaustedError,
)
from juscraper.courts.tjpr.download import BASE_URL, VISUALIZAR_URL, build_cjsg_form_body
from juscraper.courts.tjpr.inteiro_teor import SELECIONADAS_URL
from juscraper.courts.tjpr.schemas import InputCJSGTJPR
from tests._helpers import chamadas_para, load_sample, trocar, trocar_todas, url_enviada, urls_enviadas
from tests.tjpr._cjsg_contract import CJSG_MIN_COLUMNS
from tests.tjpr._helpers import (
    SEARCH_URL,
    add_busca_que_falha_na_pagina_2,
    add_ementa_completa,
    add_home,
    add_search_page,
)
from tests.tjpr._inteiro_teor_contract import add_selecionadas, fim_da_ementa, ids_pedidos, pagina_das_selecionadas

pytestmark = pytest.mark.usefixtures("pausas")  # o relógio do intervalo parado, sem dormir


@responses.activate
def test_cjsg_completa_as_ementas_com_um_pedido_por_pagina():
    """As 76 ementas cortadas das duas páginas saem inteiras em 2 pedidos, e não em um por linha."""
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_search_page("dano moral", 2, "cjsg/results_normal_page_02.html")
    add_ementa_completa()

    df = jus.scraper("tjpr").cjsg("dano moral", paginas=range(1, 3))

    pedidos = [pedido for pedido in responses.calls if "visualizarDecisao" in url_enviada(pedido.request)]
    assert [pedido.request.method for pedido in pedidos] == ["POST", "POST"]
    cortadas = df[df["id_documento"].isin([i for pedido in pedidos for i in ids_pedidos(pedido.request)])]
    assert len(cortadas) == 76
    for id_documento, ementa in zip(cortadas["id_documento"], cortadas["ementa"], strict=True):
        assert ementa.endswith(f" {fim_da_ementa(id_documento)}")
    assert not df["ementa"].str.contains("DECISÃO: ACORDAM|Leia mais|  |\\.\\.\\.$").any()
    # A nota do portal sobre onde o termo apareceu não faz parte da ementa.
    assert not df["ementa"].str.contains("A expressão foi encontrada").any()


@responses.activate
def test_cjsg_recua_para_o_pedido_individual_so_na_ementa_que_nao_casa():
    """A que a página das selecionadas não traz, e a que vem sem o trecho da lista, saem do GET, sem o destaque."""
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_ementa_completa(selecionadas=False)

    def resposta(ids: list[str]) -> str:
        pagina = pagina_das_selecionadas(ids[1:])
        return trocar_todas(pagina, "EMENTA: RECURSO INOMINADO", "EMENTA: OUTRO")

    add_selecionadas(resposta)

    df = jus.scraper("tjpr").cjsg("dano moral", paginas=1)

    individuais = [url for url in urls_enviadas() if "exibirTextoCompleto" in url]
    do_get = df["ementa"].str.contains("INDENIZAÇÃO POR DANOS MORAIS. SERVIÇOS BANCÁRIOS", regex=False)
    assert 1 < do_get.sum() == len(individuais) < 39
    assert df["id_documento"][do_get].iloc[0] in individuais[0]
    assert not df["ementa"].str.contains("OUTRO|Leia mais|\\.\\.\\.$").any()


@responses.activate
def test_cjsg_decisao_que_vem_sem_o_campo_da_ementa_recua_para_o_individual():
    """A página é a das decisões pedidas, só que sem a ementa, como a da decisão em segredo: não é página trocada."""
    add_home()
    add_search_page("quilombola", 1, "cjsg/single_page.html")
    add_ementa_completa(selecionadas=False)
    add_selecionadas(lambda ids: trocar_todas(pagina_das_selecionadas(ids), 'id="ementa', 'id="outro'))

    with pytest.warns(UserWarning, match="3 das 3 ementas .* não casaram com a lista"):
        df = jus.scraper("tjpr").cjsg("quilombola", paginas=1)

    assert len([url for url in urls_enviadas() if "exibirTextoCompleto" in url]) == 3
    assert not df["ementa"].str.contains(r"\.\.\.$").any()


@responses.activate
def test_cjsg_pagina_das_selecionadas_sem_nenhuma_das_pedidas_levanta():
    """Página trocada: seguir com um pedido por linha voltaria a estourar o limite, sem dizer por quê."""
    add_home()
    add_search_page("quilombola", 1, "cjsg/single_page.html")
    add_selecionadas(lambda _ids: "<html></html>")

    with pytest.raises(PaginaInesperadaError, match=r"trouxe 0 decisão\(ões\), e não as 3 pedidas"):
        jus.scraper("tjpr").cjsg("quilombola", paginas=1)


@responses.activate
def test_cjsg_parse_que_falha_no_meio_devolve_as_paginas_ja_completadas():
    """Páginas sem as ementas anexadas, como as de uma versão anterior: o bloqueio na 2ª não perde a 1ª."""
    add_busca_que_falha_na_pagina_2(403, {"Server": "CloudFront"})
    brutas = [load_sample("tjpr", f"cjsg/results_normal_page_0{n}.html") for n in (1, 2)]

    with pytest.raises(ColetaParcialError, match=r"parou na 2ª de 2 páginas.*resultados_brutos\[1:\]") as info:
        jus.scraper("tjpr").cjsg_parse(brutas)

    assert isinstance(info.value.__cause__, BotChallengeBlockedError)
    assert len(info.value.resultado) == 40


@responses.activate
@pytest.mark.parametrize("sequencia", [tuple, iter])
def test_cjsg_parse_completa_as_ementas_de_qualquer_sequencia(sequencia):
    add_selecionadas()

    df = jus.scraper("tjpr").cjsg_parse(sequencia([load_sample("tjpr", "cjsg/results_normal_page_01.html")]))

    assert len(df) == 40
    assert not df["ementa"].str.contains(r"\.\.\.$").any()


@responses.activate
def test_cjsg_avisa_quando_a_maioria_das_ementas_nao_casa():
    """Uma que casa não esconde as outras, que voltam a custar um pedido cada."""
    add_home()
    add_search_page("quilombola", 1, "cjsg/single_page.html")
    add_ementa_completa(selecionadas=False)
    add_selecionadas(lambda ids: pagina_das_selecionadas(ids[:1]))

    with pytest.warns(UserWarning, match="2 das 3 ementas"):
        jus.scraper("tjpr").cjsg("quilombola", paginas=1)


@responses.activate
def test_cjsg_parse_confere_todas_as_paginas_antes_do_primeiro_pedido():
    brutas = [load_sample("tjpr", f"cjsg/{nome}.html") for nome in ("results_normal_page_01", "pagina_intranet")]

    with pytest.raises(PaginaInesperadaError):
        jus.scraper("tjpr").cjsg_parse(brutas)

    assert len(responses.calls) == 0


@responses.activate
def test_cjsg_paginas_none_pagina_unica_baixa_so_a_primeira():
    """``paginas=None`` numa busca de página única lê "Última" desativada e para na página 1.

    Além da home e da página 1, a única requisição é a das ementas completas.
    """
    add_home()
    add_search_page("quilombola", 1, "cjsg/single_page.html")
    add_ementa_completa()

    df = jus.scraper("tjpr").cjsg("quilombola", paginas=None)

    assert len(df) == 5
    assert [call.request.method for call in responses.calls] == ["GET", "POST", "POST"]


@responses.activate
def test_cjsg_paginas_none_sem_contagem_levanta():
    """Primeira página sem a contagem de registros não informa o total: levanta, nunca estima.

    A contagem "N registro(s) encontrado(s)" é a fonte do total; sem ela,
    ``paginas=None`` baixava uma página só em silêncio. O erro sai depois da
    home e da primeira página, com as ementas dela, antes de qualquer outra.
    """
    add_home()
    add_ementa_completa()
    html = load_sample("tjpr", "cjsg/results_normal_page_01.html")
    add_search_page("dano moral", 1, body=trocar(html, "410614 registro(s) encontrado(s)", "", vezes=2))

    with pytest.raises(ValueError, match="não traz a contagem"):
        jus.scraper("tjpr").cjsg("dano moral", paginas=None)

    assert len(responses.calls) == 3


def _bloquear(metodo: str, url: str) -> None:
    responses.add(metodo, url, status=403, headers={"Server": "CloudFront"})


@pytest.fixture
def _sem_backoff(mocker):
    mocker.patch("time.sleep")


@pytest.mark.parametrize("com_retomada", [False, True])
@pytest.mark.parametrize(("resposta", "causa", "n_pedidos"), [
    pytest.param((403, {"Server": "CloudFront"}), BotChallengeBlockedError, 5, id="bloqueio"),
    pytest.param((503, {}), RetryExhaustedError, 7, id="fora-do-ar"),
])
@pytest.mark.usefixtures("_sem_backoff")
@responses.activate
def test_cjsg_falha_ao_completar_as_ementas_para_com_as_paginas_anteriores(
    tmp_path, resposta, causa, n_pedidos, com_retomada
):
    """A falha nas ementas da página 2 para a coleta e devolve a página 1, sem texto de erro nem ementa cortada."""
    add_busca_que_falha_na_pagina_2(*resposta)
    opcoes = {"retomada": tmp_path} if com_retomada else {}

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpr").cjsg("dano moral", paginas=range(1, 3), **opcoes)

    assert isinstance(info.value.__cause__, causa)
    assert len(responses.calls) == n_pedidos
    parcial = info.value.resultado
    assert len(parcial) == 40
    assert not parcial["ementa"].str.contains("Erro ao buscar|\\.\\.\\.$").any()


@pytest.mark.parametrize("rota", ["home", "busca", "ementas", "individual"])
@responses.activate
def test_cjsg_bloqueio_do_cloudfront_em_qualquer_pedido(rota):
    """O 403 do CloudFront levanta na hora, com a orientação, e não como um ``HTTPError`` qualquer."""
    if rota == "home":
        _bloquear(responses.GET, BASE_URL)
    else:
        add_home()
    if rota == "busca":
        _bloquear(responses.POST, SEARCH_URL)
    else:
        add_search_page("quilombola", 1, "cjsg/single_page.html")
    if rota == "ementas":
        _bloquear(responses.POST, SELECIONADAS_URL)
    else:
        add_selecionadas(lambda ids: pagina_das_selecionadas(ids[1:]))
        _bloquear(responses.GET, VISUALIZAR_URL)

    with pytest.raises(BotChallengeBlockedError, match="aguarde alguns minutos"):
        jus.scraper("tjpr").cjsg("quilombola", paginas=1)

    assert len(responses.calls) == {"home": 1, "busca": 2, "ementas": 3, "individual": 4}[rota]


def test_build_cjsg_form_body_envia_page_size_50():
    """O portal devolve 50 linhas por página e desenha o link "Última" com o ``pageSize`` enviado.

    Literal de propósito: os matchers dos outros contratos usam o próprio
    ``build_cjsg_form_body`` como valor esperado e não pegariam a volta do
    ``pageSize=10``, que inflava o link 5 vezes.
    """
    assert build_cjsg_form_body(InputCJSGTJPR(pesquisa="dano moral"), page=1)["pageSize"] == "50"


def _pagina_que_estoura_o_prazo(pesquisa: str, pagina: int) -> None:
    """Registra a home, a página 1 (se a falha é depois dela) e o prazo estourado em ``pagina``."""
    add_home()
    add_ementa_completa(cidh=True)
    if pagina > 1:
        add_search_page(pesquisa, 1, "cjsg/results_normal_page_01.html")
    add_search_page(pesquisa, pagina, body=requests.ReadTimeout("prazo estourado"))


@responses.activate
def test_cjsg_pagina_que_falha_levanta_coleta_parcial_com_as_anteriores():
    """A página 2 estoura o prazo: a 1 não se perde, e a 3 não é pedida (como no TJMG e no TJTO)."""
    _pagina_que_estoura_o_prazo("dano moral", 2)

    with pytest.raises(ColetaParcialError, match=r"a página 2 falhou.*faltam as páginas \[2, 3\],") as info:
        jus.scraper("tjpr").cjsg("dano moral", paginas=range(1, 4))

    erro = info.value
    assert isinstance(erro.__cause__, requests.ReadTimeout)
    assert [type(falha[2]) for falha in erro.falhas] == [requests.ReadTimeout]
    # As 40 linhas do TJ da página 1, já com as ementas completas. Depois da
    # falha, nada mais é pedido.
    assert len(erro.resultado) == 40
    assert set(erro.resultado.columns) >= CJSG_MIN_COLUMNS
    assert erro.resultado["ementa"].str.len().gt(0).all()
    assert not erro.resultado["ementa"].str.contains(r"\.\.\.$").any()
    assert [chamada.request.method for chamada in responses.calls] == ["GET", "POST", "POST", "POST"]


@responses.activate
def test_cjsg_coleta_parcial_respeita_incluir_corte_idh():
    _pagina_que_estoura_o_prazo("dano moral", 2)

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpr").cjsg("dano moral", paginas=2, incluir_corte_idh=True)

    assert len(info.value.resultado) == 50
    assert set(info.value.resultado["fonte"]) == {"TJPR", "Corte IDH"}
    assert not info.value.resultado["ementa"].str.contains("Erro ao buscar").any()


@responses.activate
def test_cjsg_paginas_none_falha_depois_da_primeira_levanta_coleta_parcial():
    _pagina_que_estoura_o_prazo("dano moral", 2)

    with pytest.raises(ColetaParcialError, match=r"faltam as páginas range\(2, \d+\),") as info:
        jus.scraper("tjpr").cjsg("dano moral")

    assert len(info.value.resultado) == 40


@responses.activate
def test_cjsg_download_pagina_que_falha_levanta_coleta_parcial():
    _pagina_que_estoura_o_prazo("dano moral", 2)

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpr").cjsg_download("dano moral", paginas=2)

    assert len(info.value.resultado) == 40


@responses.activate
def test_cjsg_falha_na_primeira_pagina_levanta_a_excecao_original():
    _pagina_que_estoura_o_prazo("dano moral", 1)

    with pytest.raises(requests.ReadTimeout):
        jus.scraper("tjpr").cjsg("dano moral", paginas=2)


@responses.activate
def test_cjsg_pagina_repetida_sai_uma_vez():
    """A página pedida duas vezes sai num pedido só."""
    add_home()
    add_ementa_completa()
    add_search_page("dano moral", 2, "cjsg/results_normal_page_02.html")

    brutos = jus.scraper("tjpr").cjsg_download("dano moral", paginas=[2, 2])

    assert len(brutos) == 1
    assert len(chamadas_para(SEARCH_URL)) == 1


@responses.activate
def test_cjsg_paginas_explicitas_cortadas_ao_total(caplog):
    """O total vem da menor página pedida também com ``paginas`` explícito: a além dele não é pedida.

    A página 1 do sample tem 410.614 registros, 50 por página: 8.213 páginas.
    """
    add_home()
    add_ementa_completa()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")

    with caplog.at_level("WARNING", logger="juscraper.tjpr"):
        brutos = jus.scraper("tjpr").cjsg_download("dano moral", paginas=[9000, 1])

    assert len(brutos) == 1
    assert len(chamadas_para(SEARCH_URL)) == 1
    assert "TJPR: página 9000 fora do intervalo 1-8213" in caplog.text


# --- Conferência de cada resposta ---


@pytest.mark.parametrize(
    ("pagina_2", "mensagem"),
    [
        # A página da intranet no lugar da busca.
        ("cjsg/pagina_intranet.html", "não é a página de resultados"),
        # "0 registro(s) encontrado(s)" dentro do total de 8213 páginas.
        ("cjsg/no_results.html", "deveria trazer linhas"),
        # O portal ignorou ``pageNumber`` e devolveu a página 1.
        ("cjsg/results_normal_page_01.html", "repete os itens da página 1"),
    ],
)
@responses.activate
def test_cjsg_pagina_2_reprovada_guarda_a_pagina_1(pagina_2, mensagem):
    """A página 2 que não passa na conferência é uma falha como a HTTP: a 1 fica no parcial.

    Antes, as três entravam no resultado: a intranet e a vazia como páginas
    sem linhas, a repetida como página nova.
    """
    add_home()
    add_ementa_completa()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_search_page("dano moral", 2, pagina_2)

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpr").cjsg_download("dano moral", paginas=range(1, 3))

    causa = info.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert mensagem in str(causa)
    assert causa.pagina == 2
    assert len(info.value.resultado) == 40


@responses.activate
def test_cjsg_pagina_1_que_nao_e_a_de_resultados_levanta():
    """A página da intranet no lugar da página 1: antes, a contagem ausente levantava ``ValueError`` genérico."""
    add_home()
    add_search_page("dano moral", 1, "cjsg/pagina_intranet.html")

    with pytest.raises(PaginaInesperadaError, match="não é a página de resultados") as info:
        jus.scraper("tjpr").cjsg("dano moral", paginas=1)

    assert info.value.pagina == 1


def test_cjsg_parse_da_pagina_da_intranet_levanta_como_o_download():
    """O ``cjsg_parse`` sobre a página da intranet salva levanta o erro do download, e não devolve busca vazia."""
    with pytest.raises(PaginaInesperadaError, match="não é a página de resultados"):
        jus.scraper("tjpr").cjsg_parse([load_sample("tjpr", "cjsg/pagina_intranet.html")])
