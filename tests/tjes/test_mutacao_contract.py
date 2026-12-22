"""TJES: a ``q`` montada, a união das colunas de cores diferentes e o que o client repassa ao download e à pasta.

Escritos a partir dos sobreviventes do teste de mutação (``scripts/mutacao.py tj-sul-sudeste``): o ``_params`` de
``tests/tjes/_cjsg_contract.py`` refaz a lógica de ``_q``, e o cjpg não era conferido com ``retomada``, com o
número de páginas pedido nem nas mensagens.
"""
import json

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjes.download import _q
from juscraper.courts.tjes.parse import cjsg_parse
from juscraper.courts.tjes.schemas import InputCJSGTJES
from tests._helpers import load_sample
from tests.tjes._cjsg_contract import BASE, _add_page


def _bruto(caminho: str) -> dict:
    bruto: dict = json.loads(load_sample("tjes", caminho))
    return bruto


# --- a q ---


def test_q_so_com_filtros_junta_por_and():
    inp = InputCJSGTJES(pesquisa="", relator="Fulano", orgao_julgador="Primeira Câmara Cível")

    assert _q(inp, "pje2g") == (
        'magistrado:("Fulano" OR "Fulano " OR " Fulano" OR " Fulano ")^=0 AND '
        'orgao_julgador:("Primeira Câmara Cível" OR "Primeira Câmara Cível " OR " Primeira Câmara Cível" '
        'OR " Primeira Câmara Cível ")^=0'
    )


def test_q_sem_termo_nem_filtro_busca_tudo():
    assert _q(InputCJSGTJES(pesquisa=""), "pje2g") == "*"


@pytest.mark.parametrize(
    "datas",
    [{"data_julgamento_inicio": "01/01/2024"}, {"data_julgamento_fim": "31/12/2024"}],
    ids=["so_inicio", "so_fim"],
)
def test_q_com_uma_data_so_poe_o_termo_entre_parenteses(datas):
    assert _q(InputCJSGTJES(pesquisa="dano moral", **datas), "pje2g") == "(dano moral)"


# --- parse ---


def test_parse_de_cores_diferentes_traz_as_colunas_dos_dois():
    """Uma página do ``legado`` e uma do ``pje2g`` (samples reais): ``numero_antigo`` e as colunas do PJe ficam."""
    legado = _bruto("cjsg/results_legado_page_01.json")
    pje2g = _bruto("cjsg/results_normal_page_01.json")

    df = cjsg_parse([legado, pje2g])
    so_legado = cjsg_parse([legado])
    so_pje2g = cjsg_parse([pje2g])

    assert set(df.columns) == set(so_legado.columns) | set(so_pje2g.columns)
    assert "numero_antigo" in df.columns
    assert set(so_pje2g.columns) - set(so_legado.columns)
    assert len(df) == 40


def test_parse_normaliza_ementa_e_acordao_do_legado():
    r"""O ``legado`` (sample real) traz ``\xa0`` e ``\r\n`` nos textos; ``ementa`` e ``acordao`` saem sem eles."""
    bruto = _bruto("cjsg/results_legado_page_01.json")
    for campo in ("conteudo_decisao_html", "conteudo_decisao_completa_html"):
        assert any(c in doc.get(campo, "") for doc in bruto["docs"] for c in "\xa0\r"), campo

    df = cjsg_parse([bruto])

    for coluna in ("ementa", "acordao"):
        textos = df[coluna].dropna()
        assert len(textos)
        assert not textos.str.contains("\xa0|\r").any(), coluna


# --- cjpg pelo client ---


@responses.activate
def test_cjpg_download_baixa_so_as_paginas_pedidas(mocker):
    """O sample tem 30031 páginas; ``paginas=1`` pede só a primeira."""
    mocker.patch("time.sleep")
    _add_page("obrigacao de fazer", 1, "cjpg/results_normal_page_01.json", core="pje1g")

    brutos = jus.scraper("tjes").cjpg_download("obrigacao de fazer", paginas=1)

    assert len(brutos) == 1
    assert len(responses.calls) == 1


def test_cjpg_download_sem_pesquisa_levanta_type_error():
    with pytest.raises(TypeError, match="É necessário fornecer o parâmetro 'pesquisa'"):
        jus.scraper("tjes").cjpg_download(None, paginas=1)


def test_cjpg_download_filtro_desconhecido_diz_o_metodo():
    with pytest.raises(TypeError, match=r"^TJESScraper\.cjpg_download\(\) got unexpected keyword argument"):
        jus.scraper("tjes").cjpg_download("x", paginas=1, xpto=1)


@responses.activate
def test_cjpg_com_retomada_grava_e_le_a_pasta(mocker, tmp_path):
    mocker.patch("time.sleep")
    _add_page("obrigacao de fazer", 1, "cjpg/results_normal_page_01.json", core="pje1g")
    tjes = jus.scraper("tjes")
    pasta = tmp_path / "cjpg"

    df = tjes.cjpg("obrigacao de fazer", paginas=1, retomada=pasta)
    relido = tjes.cjpg_parse(pasta)

    assert list(pasta.iterdir())
    assert len(df) == len(relido) == 20
    assert relido["processo"].tolist() == df["processo"].tolist()
    # A pasta do cjpg não serve ao cjsg, e vice-versa: o método vai gravado nela.
    with pytest.raises(ValueError, match="cjpg"):
        tjes.cjsg_parse(pasta)


@responses.activate
def test_cjsg_com_retomada_grava_a_pasta(mocker, tmp_path):
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    tjes = jus.scraper("tjes")

    df = tjes.cjsg_parse(tjes.cjsg_download("dano moral", paginas=1, retomada=tmp_path / "cjsg"))

    assert list((tmp_path / "cjsg").iterdir())
    assert len(df) == 20


@responses.activate
def test_cjsg_falha_na_pagina_2_nomeia_o_tribunal(mocker):
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    responses.add(responses.GET, BASE, body=ConnectionError("queda"))

    with pytest.raises(ColetaParcialError, match=r"^TJES: a página 2 falhou"):
        jus.scraper("tjes").cjsg("dano moral", paginas=[1, 2])


@responses.activate
def test_cjsg_pagina_1_sem_contagem_nomeia_o_tribunal(mocker):
    mocker.patch("time.sleep")
    pagina = _bruto("cjsg/results_normal_page_01.json")
    del pagina["total"]
    responses.add(responses.GET, BASE, json=pagina)

    with pytest.raises(Exception, match=r"^TJES: "):
        jus.scraper("tjes").cjsg("dano moral", paginas=1)


@responses.activate
def test_cjsg_pagina_2_sem_docs_diz_que_faltam_documentos(mocker):
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    segunda = _bruto("cjsg/results_normal_page_02.json")
    del segunda["docs"]
    responses.add(responses.GET, BASE, json=segunda)

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjes").cjsg("dano moral", paginas=[1, 2])

    causa = str(info.value.__cause__)
    assert causa.startswith("TJES")
    assert "veio sem documentos" in causa


@responses.activate
def test_cjsg_espera_o_sleep_time_default_entre_as_paginas(mocker):
    dormir = mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.json")

    jus.scraper("tjes").cjsg_download("dano moral", paginas=[1, 2])

    assert dormir.call_count == 1
    assert 0.5 < dormir.call_args.args[0] <= 1.0


@responses.activate
def test_cjpg_espera_o_sleep_time_default_entre_as_paginas(mocker):
    dormir = mocker.patch("time.sleep")
    _add_page("obrigacao de fazer", 1, "cjpg/results_normal_page_01.json", core="pje1g")
    _add_page("obrigacao de fazer", 2, "cjpg/results_normal_page_02.json", core="pje1g")

    jus.scraper("tjes").cjpg_download("obrigacao de fazer", paginas=[1, 2])

    assert dormir.call_count == 1
    assert 0.5 < dormir.call_args.args[0] <= 1.0


def test_cpopg_e_cposg_nao_implementados_nomeiam_o_tribunal():
    tjes = jus.scraper("tjes")

    with pytest.raises(NotImplementedError, match="para TJES"):
        tjes.cpopg("0000000-00.2026.8.08.0001")
    with pytest.raises(NotImplementedError, match="para TJES"):
        tjes.cposg("0000000-00.2026.8.08.0001")
