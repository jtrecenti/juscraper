"""Filter-propagation contract for TJPI cjsg.

After PR #94, ``TJPIScraper.cjsg`` wires ``data_publicacao_inicio``/``fim``
through ``apply_input_pipeline_search`` (ISO ``BACKEND_DATE_FORMAT``) to ``data_min``/``data_max``
on the GET query-string.
"""
from datetime import date
from typing import Any

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.common.identidade import atualizar_busca_gravada, identidade_da_busca
from juscraper.courts.tjpi.download import BASE_URL, build_cjsg_params
from juscraper.courts.tjpi.schemas import InputCJSGTJPI
from tests._helpers import gravar_meta_da_retomada, load_sample, meta_da_retomada, params_enviados
from tests._listas_de_opcoes import buscas_feitas, registrar_listas


@responses.activate
def test_cjsg_all_filters_land_in_query_params(mocker):
    """Every TJPI public filter must reach the GET query-string.

    ``data_publicacao_inicio``/``fim`` are wired to ``data_min``/``data_max``,
    already ISO from the schema: the portal has no judgment date filter (#1454).
    """
    mocker.patch("time.sleep")
    registrar_listas("tjpi")
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpi", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_cjsg_params(
            InputCJSGTJPI(
                pesquisa="dano moral",
                tipo="Acórdão",
                relator="AGRIMAR RODRIGUES DE ARAUJO",
                classe="AGRAVO DE INSTRUMENTO",
                orgao="1ª Câmara Especializada Cível",
                data_publicacao_inicio="2024-01-01",
                data_publicacao_fim="2024-03-31",
            ),
            page=1,
        ))],
    )

    df = jus.scraper("tjpi").cjsg(
        "dano moral",
        paginas=1,
        tipo="Acórdão",
        relator="AGRIMAR RODRIGUES DE ARAUJO",
        classe="AGRAVO DE INSTRUMENTO",
        orgao="1ª Câmara Especializada Cível",
        data_publicacao_inicio="2024-01-01",
        data_publicacao_fim="2024-03-31",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de parâmetro do backend ficam pinados aqui.
    assert params_enviados(buscas_feitas()[0]) == {
        "q": "dano moral",
        "page": "1",
        "tipo": "Acórdão",
        "relator": "AGRIMAR RODRIGUES DE ARAUJO",
        "classe": "AGRAVO DE INSTRUMENTO",
        "orgao": "1ª Câmara Especializada Cível",
        "data_min": "2024-01-01",
        "data_max": "2024-03-31",
    }


@responses.activate
def test_cjsg_data_publicacao_aceita_formato_brasileiro(mocker):
    """Datas em ``DD/MM/YYYY`` chegam coercidas em ISO ao backend.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJPI`
    e convertendo via ``coerce_brazilian_date``. Se o schema esquecer de
    declarar o ``BACKEND_DATE_FORMAT``, o backend recebe
    ``data_min=01/01/2024`` em vez de ``2024-01-01`` e o matcher dispara
    ``ConnectionError`` (refs #182, #173, #167).
    """
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpi", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_cjsg_params(
            InputCJSGTJPI(
                pesquisa="dano moral", data_publicacao_inicio="2024-01-01", data_publicacao_fim="2024-03-31"
            ),
            page=1,
        ))],
    )

    df = jus.scraper("tjpi").cjsg(
        "dano moral",
        paginas=1,
        data_publicacao_inicio="01/01/2024",
        data_publicacao_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)


def _com_o_nome_antigo(identidade: dict[str, Any]) -> dict[str, Any]:
    """A ``identidade`` como a 0.7.0 a gravava, com ``data_julgamento_*`` na busca."""
    busca = {campo.replace("publicacao", "julgamento"): valor for campo, valor in identidade["busca"].items()}
    return {**identidade, "busca": busca}


def _registrar_junho() -> None:
    """A busca real de acórdãos com o filtro em junho de 2026."""
    responses.add(responses.GET, BASE_URL, body=load_sample("tjpi", "cjsg/acordaos.html"))


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_nome_antigo_faz_a_mesma_busca_com_aviso():
    """``data_julgamento_*`` filtrava a publicação (#1454): o nome antigo dá o mesmo pedido e a mesma tabela."""
    _registrar_junho()
    tjpi = jus.scraper("tjpi")

    novo = tjpi.cjsg(
        "usucapiao extraordinario", paginas=1, data_publicacao_inicio="01/06/2026", data_publicacao_fim="30/06/2026"
    )
    with pytest.warns(DeprecationWarning, match=r"use data_publicacao_\*") as avisos:
        antigo = tjpi.cjsg(
            "usucapiao extraordinario", paginas=1, data_julgamento_inicio="01/06/2026", data_julgamento_fim="30/06/2026"
        )

    assert avisos[0].filename == __file__
    pd.testing.assert_frame_equal(antigo, novo)
    pedido, repetido = (params_enviados(chamada.request) for chamada in responses.calls)
    assert pedido == repetido
    assert (pedido["data_min"], pedido["data_max"]) == ("2026-06-01", "2026-06-30")
    assert novo["data_publicacao"].between(date(2026, 6, 1), date(2026, 6, 30)).all()


@responses.activate
def test_nome_antigo_com_o_novo_levanta_antes_do_pedido():
    with pytest.raises(ValueError, match="nome antigo"):
        jus.scraper("tjpi").cjsg("dano moral", data_julgamento_inicio="01/06/2026", data_publicacao_fim="30/06/2026")
    assert not responses.calls


@responses.activate
def test_varios_tribunais_tratam_o_tjpi_como_sem_data_de_julgamento():
    with pytest.raises(ValueError, match=r"data_julgamento_inicio \(TJPI\)"):
        jus.cjsg(["tjpi"], "dano moral", data_julgamento_inicio="01/06/2026")
    assert not responses.calls


@responses.activate
def test_retomada_antiga_sem_data_final_continua_ate_o_dia_da_primeira_sessao(tmp_path):
    """O fim que a primeira sessão preencheu está na pasta com o nome antigo; sem ele, valeria o dia de hoje."""
    _registrar_junho()
    tjpi = jus.scraper("tjpi")
    busca: dict[str, Any] = {"pesquisa": "x", "paginas": 1, "retomada": tmp_path}
    tjpi.cjsg(**busca, data_publicacao_inicio="01/06/2026", data_publicacao_fim="30/06/2026")
    gravar_meta_da_retomada(tmp_path, "identidade", _com_o_nome_antigo(meta_da_retomada(tmp_path, "identidade")))
    gravar_meta_da_retomada(tmp_path, "fins_abertos", {"data_julgamento_fim": "2026-06-30"})

    with pytest.warns(UserWarning, match=r"'data_publicacao_fim' não foi informada -- assumindo '2026-06-30'"):
        df = tjpi.cjsg(**busca, data_publicacao_inicio="01/06/2026")

    assert len(df)
    assert len(responses.calls) == 1


@pytest.mark.parametrize("datas", [{}, {"data_publicacao_inicio": "2026-06-01", "data_publicacao_fim": "2026-06-30"}])
def test_pasta_gravada_com_o_nome_antigo_e_a_mesma_busca(datas):
    """A pasta de ``retomada`` da 0.7.0 traz os campos com o nome antigo, também na busca sem data."""
    atual = identidade_da_busca(
        InputCJSGTJPI.model_validate({"pesquisa": "x", **datas}),
        tribunal="TJPI",
        metodo="cjsg",
    )
    gravada = _com_o_nome_antigo(atual)

    assert gravada != atual
    assert atualizar_busca_gravada(gravada) == atual
