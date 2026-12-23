"""Contratos offline dos catálogos do TSE (classes, relatores, eleições e normas)."""
import json

import pandas as pd
import pytest
import responses
from responses import matchers

import juscraper as jus
from juscraper.core.exceptions import InvalidJSONResponseError
from juscraper.courts.tse.download import CATALOGO_BODY
from juscraper.courts.tse.parse import CatalogoInesperadoError
from juscraper.courts.tse.schemas import TRIBUNAIS
from tests._helpers import load_sample_bytes

# Fixa a URL da pesquisa no teste, e não pelo ``catalogo_url`` que o raspador monta.
PESQUISA_URL = "https://sjur-pesquisa-api.tse.jus.br/tse/sjur-pesquisa-backend/rest/public/pesquisa"

# Método público, sub-rota do portal e colunas do DataFrame.
CATALOGOS = [
    ("listar_classes", "classes", ["sigla_classe", "descricao_classe"]),
    ("listar_relatores", "relatorias", ["relator"]),
    ("listar_eleicoes", "eleicoes", ["eleicao"]),
    ("listar_normas", "normas", ["sigla", "tipo", "numero", "ano", "norma"]),
]


def _registrar(sub_rota: str, **resposta) -> None:
    responses.add(
        responses.POST,
        f"{PESQUISA_URL}/{sub_rota}",
        # A rota responde HTTP 500 sem o corpo ``[]``.
        match=[matchers.json_params_matcher(CATALOGO_BODY)],
        **resposta,
    )


@responses.activate
@pytest.mark.parametrize(("metodo", "sub_rota", "colunas"), CATALOGOS)
def test_catalogo_devolve_uma_linha_por_item(metodo, sub_rota, colunas):
    corpo = load_sample_bytes("tse", f"catalogos/{sub_rota}.json")
    _registrar(sub_rota, body=corpo, content_type="application/json")

    df = getattr(jus.scraper("tse"), metodo)()

    assert list(df.columns) == colunas
    assert len(df) == len(json.loads(corpo)) > 0
    assert df.notna().all().all()


@responses.activate
def test_classes_e_normas_preservam_os_valores_do_portal():
    _registrar("classes", body=load_sample_bytes("tse", "catalogos/classes.json"), content_type="application/json")
    _registrar("normas", body=load_sample_bytes("tse", "catalogos/normas.json"), content_type="application/json")
    tse = jus.scraper("tse")

    classes = tse.listar_classes()
    normas = tse.listar_normas()

    assert classes.iloc[0].to_dict() == {"sigla_classe": "RESPE", "descricao_classe": "Recurso Especial Eleitoral"}
    # O portal manda a descrição com espaço no fim; ela sai como veio.
    assert "Agravo em Recurso Especial Eleitoral " in set(classes["descricao_classe"])
    assert normas.iloc[0][["sigla", "tipo", "numero", "ano"]].to_dict() == {
        "sigla": "EC117", "tipo": "EMENDA CONSTITUCIONAL", "numero": "117", "ano": "2022",
    }


@responses.activate
def test_eleicoes_saem_em_texto_como_no_portal():
    _registrar("eleicoes", body=load_sample_bytes("tse", "catalogos/eleicoes.json"), content_type="application/json")

    df = jus.scraper("tse").listar_eleicoes()

    assert df["eleicao"].tolist()[:3] == ["2026", "2024", "2022"]


@responses.activate
@pytest.mark.parametrize(("metodo", "sub_rota", "colunas"), CATALOGOS)
def test_catalogo_vazio_mantem_as_colunas(metodo, sub_rota, colunas):
    _registrar(sub_rota, json=[])

    df = getattr(jus.scraper("tse"), metodo)()

    assert df.empty
    assert list(df.columns) == colunas
    assert all(pd.api.types.is_object_dtype(tipo) for tipo in df.dtypes)


@responses.activate
@pytest.mark.parametrize(("metodo", "sub_rota", "_colunas"), CATALOGOS)
def test_envelope_de_erro_nao_vira_catalogo_vazio(metodo, sub_rota, _colunas):
    # Resposta real da busca sem token, em 16/11/2026: JSON válido, mas não é catálogo.
    _registrar(
        sub_rota,
        json={"mensagem": "Falha na verificação antirrobô.", "content": [], "totalRegistros": 0, "aggs": []},
    )

    with pytest.raises(CatalogoInesperadoError, match="antirrobô"):
        getattr(jus.scraper("tse"), metodo)()


@responses.activate
def test_itens_de_tipo_trocado_sao_recusados():
    _registrar("relatorias", body=load_sample_bytes("tse", "catalogos/classes.json"), content_type="application/json")

    with pytest.raises(CatalogoInesperadoError, match="relatorias"):
        jus.scraper("tse").listar_relatores()


@responses.activate
def test_chave_renomeada_no_backend_nao_vira_coluna_vazia():
    _registrar("classes", json=[{"sigla": "RESPE", "descricaoClasse": "Recurso Especial Eleitoral"}])

    with pytest.raises(CatalogoInesperadoError, match="siglaClasse"):
        jus.scraper("tse").listar_classes()


@responses.activate
def test_chave_nova_do_backend_entra_depois_das_colunas_conhecidas():
    _registrar("classes", json=[{"novaChave": 1, "siglaClasse": "RESPE", "descricaoClasse": "Recurso Especial"}])

    df = jus.scraper("tse").listar_classes()

    assert list(df.columns) == ["sigla_classe", "descricao_classe", "novaChave"]


@responses.activate
def test_corpo_sem_json_levanta_erro_com_contexto(mocker):
    mocker.patch("time.sleep")
    _registrar("classes", body="<html>erro</html>", content_type="text/html")

    with pytest.raises(InvalidJSONResponseError):
        jus.scraper("tse").listar_classes()

    assert len(responses.calls) == 3


@responses.activate
def test_timeout_do_perfil_e_ajustavel_por_politica(mocker):
    _registrar("eleicoes", json=["2026"])
    tse = jus.scraper("tse", politica={"catalogo": {"timeout": 7}})
    pedido = mocker.spy(tse.session, "request")

    tse.listar_eleicoes()

    assert pedido.call_args.kwargs["timeout"] == 7
    assert jus.scraper("tse")._perfis_http["catalogo"].timeout == 60  # noqa: SLF001  # default do perfil


TRE_AC_URL = PESQUISA_URL.replace("/tse/", "/tre-ac/")


@responses.activate
@pytest.mark.parametrize(
    ("metodo", "sub_rota", "colunas", "primeiro"),
    [
        ("listar_classes", "classes", ["sigla_classe", "descricao_classe"], "PC"),
        ("listar_relatores", "relatorias", ["relator"], "Adair José Longuini"),
        ("listar_eleicoes", "eleicoes", ["eleicao"], "2026"),
    ],
)
def test_catalogo_de_um_tre_vem_da_rota_do_tribunal(metodo, sub_rota, colunas, primeiro):
    corpo = load_sample_bytes("tse", f"catalogos_tre-ac/{sub_rota}.json")
    responses.add(
        responses.POST,
        f"{TRE_AC_URL}/{sub_rota}",
        match=[matchers.json_params_matcher(CATALOGO_BODY)],
        body=corpo,
        content_type="application/json",
    )

    # Maiúsculas e espaços em volta são aceitos.
    df = getattr(jus.scraper("tse"), metodo)(tribunal=" TRE-AC ")

    assert list(df.columns) == colunas
    assert len(df) == len(json.loads(corpo)) > 0
    assert df.iloc[0, 0] == primeiro


@responses.activate
def test_normas_de_todos_os_tres_vem_da_rota_tres():
    # O catálogo de normas é o mesmo arquivo em todos os tribunais (sonda de 16/11/2026).
    corpo = load_sample_bytes("tse", "catalogos/normas.json")
    responses.add(
        responses.POST, PESQUISA_URL.replace("/tse/", "/tres/") + "/normas", body=corpo, content_type="application/json"
    )

    df = jus.scraper("tse").listar_normas(tribunal="tres")

    assert len(df) == len(json.loads(corpo))


@responses.activate
@pytest.mark.parametrize("tribunal", ["tre-xx", "sp", "tjsp", "", "tse/../x", None, 3])
@pytest.mark.parametrize("metodo", [metodo for metodo, _, _ in CATALOGOS])
def test_tribunal_desconhecido_e_recusado_antes_do_pedido(metodo, tribunal):
    with pytest.raises(ValueError, match="tribunal"):
        getattr(jus.scraper("tse"), metodo)(tribunal=tribunal)

    assert len(responses.calls) == 0


def test_tribunais_sao_o_tse_os_27_tres_e_o_conjunto():
    assert len(TRIBUNAIS) == len(set(TRIBUNAIS)) == 29
    assert {"tse", "tres", "tre-sp", "tre-df"} <= set(TRIBUNAIS)
