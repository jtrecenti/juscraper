"""Contratos offline do cjsg do STM.

A busca é um GET em ``consulta.php``. Os samples saem de
``tests/fixtures/capture/stm.py`` (ver ``samples/cjsg/README.md``), menos
``waf_rejected.html``, que é a resposta direta do portal a um IP de datacenter.
"""
import datetime
import re

import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError
from juscraper.courts.stm import download as stm_download
from juscraper.courts.stm.download import BASE_URL, build_cjsg_params, cjsg_documentos, total_de_documentos
from juscraper.courts.stm.parse import COLUNAS
from tests._helpers import load_sample, params_enviados, relogio_do_intervalo

INDEX_URL = "https://jurisprudencia.stm.jus.br/index.php"


def _add_page(
    pesquisa: str, pagina: int, sample: str, buscar_em: str = "ementa", *, status: int = 200, **filtros,
) -> None:
    responses.add(
        responses.GET,
        BASE_URL,
        status=status,
        body=load_sample("stm", f"cjsg/{sample}") if status == 200 else "",
        content_type="text/html; charset=UTF-8",
        match=[query_param_matcher(build_cjsg_params(pesquisa, pagina, buscar_em, **filtros))],
    )


@responses.activate
def test_cjsg_paginas_none_baixa_todas(mocker):
    """O contador "1 - 100 de 205" dá três páginas, com ``start`` 0, 100 e 200."""
    pausas = relogio_do_intervalo(mocker)
    _add_page('"corrupção ativa"', 1, "results_normal_page_01.html")
    _add_page('"corrupção ativa"', 2, "results_normal_page_02.html")
    _add_page('"corrupção ativa"', 3, "results_normal_page_03.html")

    df = jus.scraper("stm", sleep_time=3).cjsg('"corrupção ativa"')

    assert [params_enviados(call.request)["start"] for call in responses.calls] == ["0", "100", "200"]
    assert pausas == [3, 3]
    assert list(df.columns) == COLUNAS
    assert len(df) == 205
    assert df["id_documento"].is_unique
    # Só estes campos vêm em todo documento; os demais faltam nos mais antigos.
    assert df[["processo", "classe", "relator", "data_julgamento", "ementa", "id_documento"]].notna().all().all()
    assert df["url_inteiro_teor"].dropna().str.startswith("https://").all()


@responses.activate
def test_cjsg_primeiro_documento(mocker):
    """Os valores saem como o portal os publica, com as datas em ``date``."""
    mocker.patch("time.sleep")
    _add_page("0000088-44.2014.7.07.0007", 1, "single_page.html", buscar_em="numero")

    df = jus.scraper("stm").cjsg("0000088-44.2014.7.07.0007", buscar_em="numero")

    assert len(responses.calls) == 1
    assert len(df) == 1
    linha = df.iloc[0]
    assert linha["processo"] == "0000088-44.2014.7.07.0007"
    assert linha["classe"] == "APELAÇÃO"
    assert linha["relator"] == "MARIA ELIZABETH GUIMARÃES TEIXEIRA ROCHA"
    assert linha["relator_acordao"] is None
    assert linha["revisor"] == "LUIS CARLOS GOMES MATTOS"
    assert linha["assunto"] == "1) DIREITO PENAL MILITAR,CRIMES CONTRA O PATRIMÔNIO,FURTO,FURTO ."
    assert linha["data_autuacao"] == datetime.date(2015, 3, 23)
    assert linha["data_julgamento"] == datetime.date(2015, 11, 10)
    assert linha["data_publicacao"] == datetime.date(2015, 12, 10)
    assert linha["ementa"].startswith("RECURSO DEFENSIVO. APELAÇÃO. FURTO SIMPLES.")
    assert linha["url_inteiro_teor"] == "https://www2.stm.jus.br/pesquisa/acordao/2015/50/10022722/10022722.pdf"
    assert linha["id_documento"] == "fde435a51e657229ddd7f670b2a704e3"


@responses.activate
def test_cjsg_traduz_os_controles_c1_do_windows_1252(mocker):
    """O portal põe aspas e travessões do windows-1252 no texto como controles C1; saem “ ” –."""
    mocker.patch("time.sleep")
    html = load_sample("stm", "cjsg/controles_c1.html")
    assert all(codigo in html for codigo in ("\x93", "\x94", "\x96"))
    _add_page("7000481-16.2021.7.00.0000", 1, "controles_c1.html", buscar_em="numero")

    df = jus.scraper("stm").cjsg("7000481-16.2021.7.00.0000", buscar_em="numero")

    assert len(df) == 1
    textos = [valor for valor in df.iloc[0] if isinstance(valor, str)]
    assert not any(re.search("[\x80-\x9f]", valor) for valor in textos)
    ementa = df.iloc[0]["ementa"]
    assert "“" in ementa
    assert "”" in ementa
    assert "–" in ementa


@responses.activate
def test_cjsg_relator_do_acordao(mocker):
    """``relator_acordao`` só vem nos documentos em que o relator ficou vencido."""
    mocker.patch("time.sleep")
    _add_page('"corrupção ativa"', 1, "results_normal_page_01.html")

    df = jus.scraper("stm").cjsg('"corrupção ativa"', paginas=1)

    assert df["relator_acordao"].notna().sum() == 10
    assert (df["relator_acordao"].dropna() != df.loc[df["relator_acordao"].notna(), "relator"]).all()


@responses.activate
def test_cjsg_pagina_seguinte_sem_documentos_levanta(mocker):
    """Página dentro do total que volta sem contador não vira coleta menor em silêncio."""
    mocker.patch("time.sleep")
    _add_page('"corrupção ativa"', 1, "results_normal_page_01.html")
    _add_page('"corrupção ativa"', 2, "no_results.html")

    with pytest.raises(ColetaParcialError, match="a página 2 falhou") as parcial:
        jus.scraper("stm").cjsg('"corrupção ativa"')

    assert isinstance(parcial.value.__cause__, ValueError)
    assert "página 2 da busca veio sem documentos" in str(parcial.value.__cause__)
    assert len(parcial.value.resultado) == 100


@responses.activate
def test_cjsg_paginas_pedidas(mocker):
    """``paginas=[2]`` pede só a segunda página."""
    mocker.patch("time.sleep")
    _add_page('"corrupção ativa"', 2, "results_normal_page_02.html")

    df = jus.scraper("stm").cjsg('"corrupção ativa"', paginas=[2])

    assert len(responses.calls) == 1
    assert len(df) == 100


@responses.activate
def test_cjsg_sem_resultados(mocker):
    """Busca vazia: o portal redireciona para ``index.php``, que mostra o aviso."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        BASE_URL,
        status=302,
        headers={"Location": f"{INDEX_URL}?search_filter_option=jurisprudencia&search_filter=numero"},
    )
    responses.add(
        responses.GET,
        INDEX_URL,
        body=load_sample("stm", "cjsg/no_results.html"),
        content_type="text/html; charset=UTF-8",
    )

    df = jus.scraper("stm").cjsg("0000000-00.0000.0.00.0000", buscar_em="numero")

    assert df.empty
    assert list(df.columns) == COLUNAS


@responses.activate
def test_cjsg_bloqueio_do_waf_levanta():
    """A página "Request Rejected" vem com HTTP 200 e não pode virar busca vazia."""
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("stm", "cjsg/waf_rejected.html"),
        content_type="text/html; charset=utf-8",
    )

    with pytest.raises(BotChallengeBlockedError, match="Request Rejected") as erro:
        jus.scraper("stm").cjsg("deserção")

    assert erro.value.reference == "14748640621862346384"


def test_cjsg_parse_do_bloqueio_do_waf_levanta_como_o_download():
    """O ``cjsg_parse`` sobre a página "Request Rejected" salva levanta como o download, sem devolver busca vazia."""
    with pytest.raises(BotChallengeBlockedError, match="Request Rejected") as erro:
        jus.scraper("stm").cjsg_parse([load_sample("stm", "cjsg/waf_rejected.html")])

    assert erro.value.reference == "14748640621862346384"


@responses.activate
def test_cjsg_pagina_sem_contador_levanta():
    """Página do portal sem contador nem aviso de busca vazia não vira DataFrame vazio."""
    sem_aviso = load_sample("stm", "cjsg/no_results.html").replace("Nenhum documento encontrado", "")
    responses.add(responses.GET, BASE_URL, body=sem_aviso, content_type="text/html; charset=UTF-8")

    with pytest.raises(ValueError, match="não traz a contagem"):
        jus.scraper("stm").cjsg("deserção")


def test_total_de_documentos_ementa_com_o_aviso_sem_contador_nao_zera():
    """Sem o contador, a ementa que cita o aviso de busca vazia fora do ``div.alert-danger`` não vira 0."""
    html = load_sample("stm", "cjsg/single_page.html")
    contador = '<div class="row message">'
    ementa = '<blockquote data-id="ementa">'
    assert html.count(contador) == 1
    assert html.count(ementa) == 1
    html = html.replace(contador, '<div class="row">')
    html = html.replace(ementa, f"{ementa}Nenhum documento encontrado nos autos. ")
    assert total_de_documentos(html) is None
    assert cjsg_documentos(html) is None
    assert total_de_documentos(load_sample("stm", "cjsg/no_results.html")) == 0


def test_cjsg_documentos_le_contagem_e_ids_da_pagina():
    """O gancho da conferência: documentos e ids da página, ``(0, [])`` no aviso, ``None`` sem contador nem aviso."""
    lidos = cjsg_documentos(load_sample("stm", "cjsg/results_normal_page_02.html"))
    assert lidos is not None
    n_itens, ids = lidos
    assert n_itens == len(ids) == 100
    assert len(set(ids)) == 100
    assert cjsg_documentos(load_sample("stm", "cjsg/no_results.html")) == (0, [])
    sem_aviso = load_sample("stm", "cjsg/no_results.html").replace("Nenhum documento encontrado", "")
    assert cjsg_documentos(sem_aviso) is None


@pytest.mark.parametrize("sample", ["cjsg/results_normal_page_02.html", "cjsg/no_results.html"])
def test_trecho_da_contagem_termina_no_fim_de_uma_tag(mocker, sample):
    """Cortado dentro de um atributo, a libxml2 2.11 e 2.12 dão erro fatal falso e a página seria recusada."""
    ler = mocker.spy(stm_download, "extract_count_with_cascade")
    assert total_de_documentos(load_sample("stm", sample)) is not None
    trecho = ler.call_args_list[-1].args[0]
    assert trecho.endswith(">")
    assert len(trecho) <= stm_download._COUNT_TRECHO  # noqa: SLF001 - o tamanho do trecho é o ponto do teste


def test_total_de_documentos_le_o_aviso_maiusculo_no_trecho():
    """O aviso lido no trecho do ``div.alert-danger`` não diferencia maiúsculas, como o ``AvisoVazio``."""
    aviso = "Nenhum documento encontrado"
    html = load_sample("stm", "cjsg/no_results.html").replace(aviso, aviso.upper())
    assert total_de_documentos(html) == 0
