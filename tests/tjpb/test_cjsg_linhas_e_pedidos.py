"""Linhas inteiras do ``cjsg`` do TJPB nos samples reais, o corpo literal da busca, a retomada e o pós-filtro."""
import json
from datetime import date

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjpb.download import CLASSES_URL, SEARCH_URL
from tests._helpers import corpo_json_enviado, load_sample, timeout_enviado
from tests.tjpb._helpers import add_get_classes

_COLUNAS = [
    "processo", "ementa", "data_julgamento", "data_documento", "instancia", "tipo_decisao", "id_documento",
]
_PAGINAS = {1: "results_normal_page_01", 2: "results_normal_page_02"}


def _sample(nome: str) -> str:
    return load_sample("tjpb", f"cjsg/{nome}.json")


def _portal(*, falha_na_pagina: int | None = None) -> None:
    """O GET de classes e o POST da busca, que serve o sample real da página pedida no corpo."""
    add_get_classes()

    def responder(request):
        pagina = corpo_json_enviado(request)["page"]
        if pagina == falha_na_pagina:
            return (500, {}, "")
        return (200, {}, _sample(_PAGINAS[pagina]))

    responses.add_callback(responses.POST, SEARCH_URL, callback=responder, content_type="application/json")


def test_cjsg_parse_traz_cada_campo_da_decisao_no_sample():
    df = jus.scraper("tjpb").cjsg_parse([json.loads(_sample("results_normal_page_01"))])

    assert list(df.columns) == _COLUNAS
    assert len(df) == 10
    assert df.iloc[0].to_dict() == {
        "processo": "0803201-29.2015.8.15.0751",
        "ementa": "  Processo nº: 0803201-29.2015.8.15.0751 Classe: RECURSO INOMINADO (460) Assuntos: [Indenização por "
        "Dano Moral] RECORRENTE: Parte Ficticia 1 RECORRIDO: TELEMAR NORTE LESTE S/A        ",
        "data_julgamento": date(2024, 8, 23),
        "data_documento": pd.NaT,
        "instancia": None,
        "tipo_decisao": None,  # quem o põe na página é o download
        "id_documento": "AZGBeMGTVRNZWoBh1-rr",
    }
    segunda = df.iloc[1].to_dict()
    assert (segunda["processo"], segunda["data_julgamento"]) == ("0811958-76.2023.8.15.0251", date(2025, 4, 12))
    assert segunda["ementa"].startswith("Ementa: DIREITO DO CONSUMIDOR. RECURSO INOMINADO.")
    assert segunda["ementa"].endswith("Alegação de que a...")


@responses.activate
def test_busca_sem_filtros_manda_os_campos_vazios_e_a_pagina_de_cada_pedido(mocker):
    """O corpo literal das páginas 1 e 2: o filtro ausente vai como ``""``."""
    mocker.patch("time.sleep")
    _portal()

    brutos = jus.scraper("tjpb").cjsg_download("dano moral", paginas=range(1, 3))

    corpos = [corpo_json_enviado(c.request) for c in responses.calls if c.request.method == "POST"]
    filtros = {
        "ementa": "dano moral", "teor": "", "nr_processo": "", "id_classe_judicial": "", "id_orgao_julgador": "",
        "id_relator": "", "dt_inicio": "", "dt_fim": "", "id_origem": "8,2", "decisoes": False,
    }
    assert corpos == [{"jurisprudencia": filtros, "page": 1}, {"jurisprudencia": filtros, "page": 2}]
    esperados = [json.loads(_sample(_PAGINAS[pagina])) for pagina in (1, 2)]
    for esperado in esperados:
        for hit in esperado["hits"]:
            hit["tipo_decisao"] = "acordao"  # o download põe o tipo pedido, que o portal não repete
    assert brutos == esperados


@responses.activate
def test_pagina_alem_do_teto_levanta_sem_nenhum_pedido():
    with pytest.raises(ValueError, match="TJPB"):
        jus.scraper("tjpb").cjsg_download("dano moral", paginas=[1001])

    assert len(responses.calls) == 0


@responses.activate
def test_token_sai_pelo_perfil_classes(mocker):
    """O GET de classes leva o timeout do perfil ``classes``, ajustável por ``politica``."""
    mocker.patch("time.sleep")
    _portal()

    jus.scraper("tjpb", politica={"classes": {"timeout": 7}}).cjsg_download("dano moral", paginas=1)

    assert responses.calls[0].request.url == CLASSES_URL
    assert timeout_enviado(responses.calls[0].request) == 7


@responses.activate
def test_retomada_grava_as_paginas_e_a_leitura_da_pasta_da_a_mesma_tabela(mocker, tmp_path):
    mocker.patch("time.sleep")
    _portal()
    tjpb = jus.scraper("tjpb")
    sem_retomada = tjpb.cjsg_parse(tjpb.cjsg_download("dano moral", paginas=range(1, 3)))
    feitas = len(responses.calls)

    pasta = tjpb.cjsg_download("dano moral", paginas=range(1, 3), retomada=tmp_path / "coleta")
    pd.testing.assert_frame_equal(tjpb.cjsg_parse(pasta), sem_retomada)
    feitas_com_retomada = len(responses.calls)

    jus.scraper("tjpb").cjsg_download("dano moral", paginas=range(1, 3), retomada=tmp_path / "coleta")
    assert feitas_com_retomada > feitas
    assert len(responses.calls) == feitas_com_retomada


@responses.activate
def test_todas_faz_uma_busca_por_tipo_e_cada_linha_sai_com_o_seu(mocker, tmp_path):
    """``decisoes="todas"``: os acórdãos e depois as monocráticas, cada busca com a sua parte da pasta."""
    mocker.patch("time.sleep")
    _portal()
    tjpb = jus.scraper("tjpb")

    df = tjpb.cjsg("dano moral", paginas=range(1, 3), decisoes="todas", retomada=tmp_path / "coleta")

    buscas = [corpo_json_enviado(c.request) for c in responses.calls if c.request.method == "POST"]
    assert [(busca["jurisprudencia"]["decisoes"], busca["page"]) for busca in buscas] == [
        (False, 1), (False, 2), (True, 1), (True, 2),
    ]
    assert df["tipo_decisao"].tolist() == ["acordao"] * 20 + ["monocratica"] * 20
    pedidos = len(responses.calls)
    de_novo = jus.scraper("tjpb").cjsg(
        "dano moral", paginas=range(1, 3), decisoes="todas", retomada=tmp_path / "coleta"
    )
    pd.testing.assert_frame_equal(de_novo, df)
    assert len(responses.calls) == pedidos


@responses.activate
def test_pos_filtro_devolve_indice_novo_sem_coluna_a_mais(mocker):
    mocker.patch("time.sleep")
    _portal()

    df = jus.scraper("tjpb").cjsg(
        "dano moral", paginas=1, data_julgamento_inicio="2024-01-01", data_julgamento_fim="2025-12-31"
    )

    assert list(df.columns) == _COLUNAS
    assert df.index.tolist() == list(range(6))
    assert df["processo"].iloc[0] == "0803201-29.2015.8.15.0751"


@responses.activate
def test_pos_filtro_da_coleta_parcial_corta_os_dois_lados_da_janela(mocker):
    """A página 2 falha: o ``resultado`` só traz as decisões de 2023 e 2024 da página 1."""
    mocker.patch("time.sleep")
    _portal(falha_na_pagina=2)

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tjpb").cjsg(
            "dano moral", paginas=[1, 2], data_julgamento_inicio="01/01/2023", data_julgamento_fim="31/12/2024"
        )

    datas = erro.value.resultado["data_julgamento"]
    assert len(datas) == 5  # 3 de 2023 + 2 de 2024
    assert (datas.min(), datas.max()) == (date(2023, 2, 13), date(2024, 8, 23))
