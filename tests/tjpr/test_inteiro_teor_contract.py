"""Contratos de ``incluir_inteiro_teor`` no cjsg do TJPR, e das colunas que levam ao inteiro teor.

O texto vem de ``visualizarDecisao.do?actionType=visualizar``, um pedido por
página de resultados. ``inteiro_teor_completo.html`` é a resposta real, sem
cortes, para um acórdão, uma monocrática, uma decisão em segredo de justiça e
uma de 1998 publicada sem o texto.
"""
import re

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError, PaginaInesperadaError
from juscraper.core.html import anexar_json
from juscraper.courts.tjpr.inteiro_teor import SELECIONADAS_URL, ler_textos
from juscraper.courts.tjpr.parse import ID_DOS_TEXTOS, cjsg_parse
from tests._helpers import load_sample
from tests.tjpr._helpers import add_ementa_completa, add_home, add_search_page
from tests.tjpr._inteiro_teor_contract import (
    ACORDAO,
    EM_SEGREDO,
    MONOCRATICA,
    TEXTO_VAZIO,
    add_selecionadas,
    ids_pedidos,
    pagina_das_selecionadas,
)

pytestmark = pytest.mark.usefixtures("pausas")

PESQUISA = "dano moral"
PAGINA_1, PAGINA_2 = (f"cjsg/results_normal_page_0{n}.html" for n in (1, 2))


def _pedidos_do_texto() -> list[responses.Call]:
    return [call for call in responses.calls if call.request.url == SELECIONADAS_URL]


def _add_busca(*, selecionadas: bool = False) -> None:
    add_home()
    add_search_page(PESQUISA, 1, PAGINA_1)
    add_search_page(PESQUISA, 2, PAGINA_2)
    add_ementa_completa(cidh=True, selecionadas=selecionadas)


def test_sample_traz_o_texto_ate_a_assinatura():
    textos = ler_textos(load_sample("tjpr", "cjsg/inteiro_teor_completo.html"))

    assert set(textos) == {ACORDAO, MONOCRATICA, EM_SEGREDO, TEXTO_VAZIO}
    acordao, monocratica = textos[ACORDAO] or "", textos[MONOCRATICA] or ""
    assert acordao.startswith("TRIBUNAL DE JUSTIÇA DO ESTADO DO PARANÁ\n")
    assert acordao.endswith("26 de junho de 2026\nManuela Tallão Benke\nJuíza Relatora")
    assert "DECISÃO MONOCRÁTICA" in monocratica
    assert monocratica.endswith("Juiz de Direito Substituto em 2º Grau\nRelator Convocado")
    assert not re.search(r"<br|&\w+;|\xa0", acordao + monocratica)
    # O portal publica as duas sem o texto; nenhuma é sinal de página mudada, que sairia None.
    assert textos[EM_SEGREDO] == textos[TEXTO_VAZIO] == ""


def test_texto_do_portal_com_menor_solto_e_controle_nao_se_perde():
    """O portal não escapa o texto: a URL entre ``<`` e ``>`` (decisão de 2016) e o binário (de 1998) viram tag."""
    html = pagina_das_selecionadas(["1"], texto='<div id="texto{id}">Fonte: <http://a.br/x>\x00\x01.<BR>a<b</div>')

    assert ler_textos(html) == {"1": "Fonte: <http://a.br/x>.\na<b"}


def test_controle_dentro_da_marcacao_nao_muda_o_texto():
    r"""O controle sai antes de o ``<`` solto ser escapado: "<br\x01abc>" não é ``<br>``, e "<\x01br>" é."""
    html = pagina_das_selecionadas(["1"], texto='<div id="texto{id}">A<br\x01abc>B<\x01br>C&\x01quot;</div>')

    assert ler_textos(html) == {"1": 'A<brabc>B\nC"'}


def test_texto_com_fim_de_div_e_e_comercial_sai_inteiro():
    """O texto não escapado: o ``</div>`` citado não corta a decisão, nem ``&sect`` vira "§" na URL."""
    html = pagina_das_selecionadas(["1", "2"], texto='<div id="texto{id}">Antes </div> depois: a.br?x=1&sect=2</div>')

    assert ler_textos(html) == dict.fromkeys(["1", "2"], "Antes </div> depois: a.br?x=1&sect=2")


@pytest.mark.parametrize(("sample", "tipos"), [
    (PAGINA_1, {"acordao": 18, "monocratica": 22}),
    ("cjsg/results_sem_termo.html", None),
])
def test_id_tipo_e_url_de_cada_decisao(sample, tipos):
    df = cjsg_parse([load_sample("tjpr", sample)])

    assert df["id_documento"].str.fullmatch(r"\d+").all()
    assert df["id_documento"].is_unique
    assert set(zip(df["tipo_decisao"], df["tipo_decisao_portal"], strict=True)) <= {
        ("acordao", "Acórdão"), ("monocratica", "Decisão monocrática"),
    }
    if tipos is not None:
        assert df["tipo_decisao"].value_counts().to_dict() == tipos
    for id_documento, url in zip(df["id_documento"], df["url_documento"], strict=True):
        assert url.startswith(f"https://portal.tjpr.jus.br/jurisprudencia/j/{id_documento}/")
        assert re.fullmatch(r"[!-~]+", url)


@responses.activate
def test_cjsg_padrao_nao_traz_o_texto():
    """Sem a opção, o pedido das selecionadas leva só as decisões de ementa cortada, 39 das 40."""
    _add_busca(selecionadas=True)

    df = jus.scraper("tjpr").cjsg(PESQUISA, paginas=1)

    assert "inteiro_teor" not in df.columns
    assert [len(ids_pedidos(call.request)) for call in _pedidos_do_texto()] == [39]


@responses.activate
def test_cjsg_com_inteiro_teor_faz_um_pedido_por_pagina(pausas):
    _add_busca()
    add_selecionadas()

    df = jus.scraper("tjpr", sleep_time=2).cjsg(
        PESQUISA, paginas=range(1, 3), incluir_inteiro_teor=True, incluir_corte_idh=True
    )

    assert list(df.columns) == [
        "processo", "orgao_julgador", "instancia", "relator", "data_julgamento", "ementa", "inteiro_teor",
        "id_documento", "tipo_decisao", "tipo_decisao_portal", "url_documento", "fonte", "caso",
    ]
    tj = df[df["fonte"] == "TJPR"]
    assert (tj["inteiro_teor"] == "Voto de " + tj["id_documento"] + ".\nÉ como voto.").all()
    # As da Corte IDH têm outra numeração, e não vão no pedido.
    assert df.loc[df["fonte"] == "Corte IDH", ["inteiro_teor", "id_documento", "url_documento"]].isna().all().all()
    pedidos = [ids_pedidos(call.request) for call in _pedidos_do_texto()]
    assert pedidos == [list(tj["id_documento"][:40]), list(tj["id_documento"][40:])]
    assert not tj["ementa"].str.contains(r"\.\.\.$").any()
    # Uma antes de cada pedido depois da home: as 2 buscas, os 2 textos e as 15 ementas cortadas da Corte IDH.
    assert pausas == [2] * 19


@responses.activate
def test_texto_pedido_e_o_minimo_que_o_portal_aceita():
    """Sem ``page`` a partir de 1, o portal devolve a seleção anterior da sessão ou nenhuma (sonda de 24/12/2026)."""
    _add_busca()
    add_selecionadas()

    jus.scraper("tjpr").cjsg_download(PESQUISA, paginas=1, incluir_inteiro_teor=True)

    corpo = str(_pedidos_do_texto()[0].request.body)
    assert corpo.startswith("pageSize=50&pageNumber=1&page=1&criterioPesquisa=&idsSelecionados=")


@responses.activate
def test_cjsg_parse_le_o_texto_das_paginas_baixadas_com_ele():
    _add_busca()
    add_selecionadas()
    tjpr = jus.scraper("tjpr")

    brutos = tjpr.cjsg_download(PESQUISA, paginas=1, incluir_inteiro_teor=True)
    df = tjpr.cjsg_parse(brutos)

    assert df["inteiro_teor"].notna().all()
    assert len(_pedidos_do_texto()) == 1


@responses.activate
def test_busca_sem_resultado_traz_a_coluna_sem_pedir_o_texto():
    add_home()
    add_search_page("nada", 1, "cjsg/no_results.html")

    df = jus.scraper("tjpr").cjsg("nada", paginas=1, incluir_inteiro_teor=True)

    assert df.empty
    assert "inteiro_teor" in df.columns
    assert _pedidos_do_texto() == []


@responses.activate
def test_pagina_alem_do_total_traz_a_coluna():
    add_home()
    add_search_page("quilombola", 9, "cjsg/single_page.html")
    add_selecionadas()

    df = jus.scraper("tjpr").cjsg("quilombola", paginas=[9], incluir_inteiro_teor=True)

    assert df.empty
    assert "inteiro_teor" in df.columns


def test_decisao_publicada_sem_texto_sai_none_sem_aviso():
    html = load_sample("tjpr", PAGINA_1)
    ids = cjsg_parse([html])["id_documento"]

    df = cjsg_parse([anexar_json(html, ID_DOS_TEXTOS, dict.fromkeys(ids, ""))])

    assert df["inteiro_teor"].isna().all()


@responses.activate
def test_decisao_publica_sem_o_div_do_texto_avisa():
    """Fora de segredo de justiça, o ``div`` sempre veio; a falta indica que o portal mudou a página."""
    _add_busca()
    add_selecionadas(lambda ids: pagina_das_selecionadas(ids, texto=""))

    with pytest.warns(UserWarning, match=r"40 decisão\(ões\) fora de segredo de justiça sem o inteiro teor"):
        df = jus.scraper("tjpr").cjsg(PESQUISA, paginas=1, incluir_inteiro_teor=True)

    assert df["inteiro_teor"].isna().all()


@pytest.mark.parametrize("resposta", [
    lambda _ids: pagina_das_selecionadas([]),
    lambda ids: pagina_das_selecionadas(ids[:-1]),
    lambda ids: pagina_das_selecionadas([*ids[:-1], "999"]),
], ids=["nenhuma", "falta-uma", "outra"])
@responses.activate
def test_texto_de_outras_decisoes_levanta(resposta):
    """O portal guarda a seleção na sessão: a resposta com outras decisões não pode virar texto da linha errada."""
    _add_busca()
    add_selecionadas(resposta)

    with pytest.raises(PaginaInesperadaError, match="não as 40 pedidas"):
        jus.scraper("tjpr").cjsg(PESQUISA, paginas=1, incluir_inteiro_teor=True)


@responses.activate
def test_bloqueio_do_cloudfront_sai_sem_nova_tentativa():
    _add_busca()
    responses.add(responses.POST, SELECIONADAS_URL, status=403, headers={"Server": "CloudFront"})

    with pytest.raises(BotChallengeBlockedError, match="aguarde alguns minutos"):
        jus.scraper("tjpr").cjsg(PESQUISA, paginas=1, incluir_inteiro_teor=True)

    assert len(_pedidos_do_texto()) == 1


@responses.activate
def test_retomada_completa_a_pagina_que_ficou_sem_o_texto(tmp_path):
    _add_busca()
    add_selecionadas()
    completa = jus.scraper("tjpr").cjsg(PESQUISA, paginas=range(1, 3), incluir_inteiro_teor=True)
    responses.reset()

    _add_busca()
    pagina_2 = cjsg_parse([load_sample("tjpr", PAGINA_2)])["id_documento"]
    add_selecionadas(lambda ids: pagina_das_selecionadas([] if ids == list(pagina_2) else ids))
    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tjpr").cjsg(PESQUISA, paginas=range(1, 3), incluir_inteiro_teor=True, retomada=tmp_path)
    assert erro.value.resultado["inteiro_teor"].notna().all()
    responses.reset()

    _add_busca()
    add_selecionadas()
    df = jus.scraper("tjpr").cjsg(PESQUISA, paginas=range(1, 3), incluir_inteiro_teor=True, retomada=tmp_path)

    pd.testing.assert_frame_equal(df, completa)
    # Da primeira página, já gravada, a sessão retomada só lê o total; o texto é o da que faltava.
    primeiros = [ids_pedidos(call.request)[0] for call in _pedidos_do_texto()]
    assert primeiros == [df["id_documento"][40]]


@responses.activate
def test_pasta_sem_o_texto_nao_serve_a_busca_com_ele(tmp_path):
    _add_busca(selecionadas=True)
    tjpr = jus.scraper("tjpr")
    tjpr.cjsg(PESQUISA, paginas=1, retomada=tmp_path)

    with pytest.raises(ValueError, match="incluir_inteiro_teor"):
        tjpr.cjsg(PESQUISA, paginas=1, incluir_inteiro_teor=True, retomada=tmp_path)
