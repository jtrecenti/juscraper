"""Contratos offline para o agregador PDPJ.

Cada teste mocka o endpoint REST GET correspondente via :mod:`responses`
e valida o shape do DataFrame produzido. Os samples vivem em
``tests/pdpj/samples/`` e foram capturados contra a API real
(``api-processo-integracao.data-lake.pdpj.jus.br``) com um JWT valido.
"""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlparse

import jwt
import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.aggregators.pdpj.download import BASE_URL
from juscraper.aggregators.pdpj.params import _QUERY_PARAM_MAP, _to_query_params
from juscraper.aggregators.pdpj.parse import (
    build_documento_rows,
    build_movimento_rows,
    build_parte_rows,
    build_processo_row,
    parse_pesquisa_response,
)
from juscraper.aggregators.pdpj.schemas import InputPesquisaPdpj
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from tests._helpers import assert_unknown_kwarg_raises, load_sample, query_param_subset_matcher

# Token JWT minimo (header + payload com ``exp`` futura) so para passar pelo
# decoder do PyJWT em ``PdpjScraper.auth``. Nao bate com nenhuma chave real --
# os testes mockam a rede e nunca enviam ele para fora.
FAKE_TOKEN = (
    "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
    "eyJzdWIiOiJ0ZXN0IiwiZXhwIjo5OTk5OTk5OTk5LCJpYXQiOjE3MDAwMDAwMDB9."
)


def _mk_scraper():
    s = jus.scraper("pdpj", sleep_time=0)
    s.auth(FAKE_TOKEN)
    return s


# ---------------------------------------------------------------------
# existe
# ---------------------------------------------------------------------

@responses.activate
def test_existe_str_returns_bool():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/10029886420194014100/existe",
        body="true",
        status=200,
        content_type="application/json",
    )
    out = _mk_scraper().existe("10029886420194014100")
    assert out is True


@responses.activate
def test_existe_list_returns_dataframe():
    for cnj, body in [
        ("10029886420194014100", "true"),
        ("00000000000000000000", "false"),
    ]:
        responses.add(
            responses.GET,
            f"{BASE_URL}/processos/{cnj}/existe",
            body=body, status=200, content_type="application/json",
        )
    df = _mk_scraper().existe(["10029886420194014100", "00000000000000000000"])
    assert isinstance(df, pd.DataFrame)
    assert list(df.columns) == ["processo", "existe", "motivo_falha"]
    assert bool(df.iloc[0]["existe"]) is True
    assert bool(df.iloc[1]["existe"]) is False
    assert df["motivo_falha"].isna().all()


def test_existe_requires_auth():
    s = jus.scraper("pdpj")
    with pytest.raises(RuntimeError, match="Autenticacao necessaria"):
        s.existe("10029886420194014100")


# ---------------------------------------------------------------------
# cpopg
# ---------------------------------------------------------------------

CPOPG_REQUIRED_COLUMNS = {
    "processo",
    "numero_processo",
    "id",
    "sigla_tribunal",
    "segmento_justica",
    "data_atualizacao",
    "detalhes",
}


@responses.activate
def test_cpopg_processo_encontrado():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/10029886420194014100",
        body=load_sample("pdpj", "cpopg/processo_encontrado.json"),
        status=200,
        content_type="application/json",
    )
    df = _mk_scraper().cpopg("10029886420194014100")
    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CPOPG_REQUIRED_COLUMNS
    assert len(df) == 1
    row = df.iloc[0]
    assert row["processo"] == "10029886420194014100"
    assert row["sigla_tribunal"] == "TRF1"
    assert isinstance(row["detalhes"], dict)


@responses.activate
def test_cpopg_processo_nao_encontrado():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/00000000000000000000",
        body=load_sample("pdpj", "cpopg/processo_nao_encontrado.json"),
        status=200,
        content_type="application/json",
    )
    df = _mk_scraper().cpopg("00000000000000000000")
    assert len(df) == 1
    assert df.iloc[0]["status_consulta"] == "Nao encontrado"
    assert df.iloc[0]["detalhes"] is None


@responses.activate
def test_cpopg_aceita_lista_e_normaliza_cnj():
    """Cnj com mascara e digitos extras deve ser limpo antes de virar URL."""
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/10029886420194014100",
        body=load_sample("pdpj", "cpopg/processo_encontrado.json"),
        status=200,
        content_type="application/json",
    )
    df = _mk_scraper().cpopg(["1002988-64.2019.4.01.4100"])
    assert len(df) == 1
    assert df.iloc[0]["processo"] == "10029886420194014100"


# ---------------------------------------------------------------------
# documentos / movimentos / partes
# ---------------------------------------------------------------------

@responses.activate
def test_documentos_lista_normal():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/10029886420194014100/documentos",
        body=load_sample("pdpj", "documentos/lista_normal.json"),
        status=200,
        content_type="application/json",
    )
    df = _mk_scraper().documentos("10029886420194014100")
    assert {"processo", "id_documento", "nome", "tipo_nome", "arquivo_id"} <= set(df.columns)
    assert len(df) > 0
    # id_documento deve ser UUID
    assert df.iloc[0]["id_documento"]
    assert re.match(r"^[0-9a-f]{8}-", str(df.iloc[0]["id_documento"]))


@responses.activate
def test_documentos_lista_vazia():
    """Processo sem documentos: a resposta real com ``documentos`` vazio."""
    resposta = json.loads(load_sample("pdpj", "documentos/lista_normal.json"))
    resposta["documentos"] = []
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/10029886420194014100/documentos",
        json=resposta,
        status=200,
    )
    df = _mk_scraper().documentos("10029886420194014100")
    assert df.empty


@responses.activate
def test_movimentos_lista_normal():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/10029886420194014100/movimentos",
        body=load_sample("pdpj", "movimentos/lista_normal.json"),
        status=200,
        content_type="application/json",
    )
    df = _mk_scraper().movimentos("10029886420194014100")
    assert {"processo", "sequencia", "data_hora", "descricao", "tipo_nome"} <= set(df.columns)
    assert len(df) > 0


@responses.activate
def test_partes_lista_normal():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/10029886420194014100/partes",
        body=load_sample("pdpj", "partes/lista_normal.json"),
        status=200,
        content_type="application/json",
    )
    df = _mk_scraper().partes("10029886420194014100")
    assert {"processo", "polo", "tipo_parte", "nome", "tipo_pessoa"} <= set(df.columns)
    assert len(df) > 0


# ---------------------------------------------------------------------
# pesquisa / contar
# ---------------------------------------------------------------------

@responses.activate
def test_pesquisa_single_page():
    sample = load_sample("pdpj", "pesquisa/single_page.json")
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos",
        body=sample,
        status=200,
        content_type="application/json",
        match=[query_param_subset_matcher({
            "numeroProcesso": "10029886420194014100",
        })],
    )
    df = _mk_scraper().pesquisa(numero_processo="10029886420194014100", paginas=1)
    assert {"numero_processo", "id", "sigla_tribunal"} <= set(df.columns)
    assert len(df) == 1


@responses.activate
def test_pesquisa_lista_orgao_julgador_vira_csv():
    """``id_orgao_julgador=[1, 2]`` deve virar ``"1,2"`` na querystring."""
    captured: dict[str, str] = {}

    def _matcher(request):
        qs = parse_qs(urlparse(request.url).query, keep_blank_values=True)
        captured["idOrgaoJulgador"] = qs.get("idOrgaoJulgador", [""])[0]
        return True, ""

    responses.add(
        responses.GET,
        f"{BASE_URL}/processos",
        json={"total": 0, "content": [], "searchAfter": None},
        status=200,
        match=[_matcher],
    )
    _mk_scraper().pesquisa(id_orgao_julgador=["12345", "67890"], paginas=1)
    assert captured["idOrgaoJulgador"] == "12345,67890"


@responses.activate
@pytest.mark.parametrize("paginas", [0, -1, [], [0], [2, -1], range(3, 0, -1)])
def test_pesquisa_rejeita_paginas_invalidas_sem_requisicao(paginas):
    """``paginas`` fora do contrato de ``PaginasMixin`` falha antes da API.

    Sem mock registrado, qualquer requisicao levantaria ``ConnectionError``.
    """
    with pytest.raises(ValidationError, match="paginas"):
        _mk_scraper().pesquisa(tribunal="TRF1", paginas=paginas)
    assert len(responses.calls) == 0


@responses.activate
def test_range_com_passo_para_na_ultima_pedida_e_guarda_so_as_pedidas():
    """``range(1, 10, 3)`` segue o cursor até a página 7, não até a 9, e guarda só as páginas 1, 4 e 7."""
    pagina = json.loads(load_sample("pdpj", "pesquisa/single_page.json"))
    pagina["searchAfter"] = pagina.get("searchAfter") or ["cursor"]
    for n in range(9):
        # Cada página com processos e cursor próprios: a que devolve o cursor que recebeu levanta.
        conteudo = [{**processo, "id": f"{processo['id']}-{n}"} for processo in pagina["content"]]
        cursor = [*pagina["searchAfter"][:-1], f"{pagina['searchAfter'][-1]}-{n}"]
        responses.add(
            responses.GET, f"{BASE_URL}/processos", json={**pagina, "content": conteudo, "searchAfter": cursor},
            status=200,
        )

    df = _mk_scraper().pesquisa(tribunal="TRF1", paginas=range(1, 10, 3))

    assert len(responses.calls) == 7
    assert len(df) == 3 * len(pagina["content"])


@pytest.mark.parametrize("paginas", [True, [True], [1, True]])
def test_input_pesquisa_rejeita_paginas_bool(paginas):
    """Usado direto, o schema nao coage ``True`` para a pagina 1."""
    with pytest.raises(ValidationError, match="paginas"):
        InputPesquisaPdpj(paginas=paginas)


@responses.activate
def test_pesquisa_kwarg_desconhecido_raises_typeerror():
    s = _mk_scraper()
    assert_unknown_kwarg_raises(s.pesquisa, "parametro_inventado", paginas=1)


@responses.activate
def test_contar_returns_int():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos:contar",
        body="42",
        status=200,
        content_type="application/json",
    )
    total = _mk_scraper().contar(numero_processo="10029886420194014100")
    assert total == 42


@responses.activate
def test_contar_aceita_resposta_json_dict():
    """Algumas versoes da API embrulham o total em ``{"total": N}``."""
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos:contar",
        json={"total": 7},
        status=200,
    )
    assert _mk_scraper().contar(tribunal="TRF1") == 7


@pytest.mark.parametrize("filtro", ["fase", "situacao_atual", "tipo_operacao"])
def test_contar_rejeita_filtros_so_da_pesquisa(filtro):
    """Motivo no comentario de ``InputContarPdpj``."""
    assert_unknown_kwarg_raises(_mk_scraper().contar, filtro)


# ---------------------------------------------------------------------
# auth
# ---------------------------------------------------------------------

def test_auth_token_invalido_raises_valueerror():
    s = jus.scraper("pdpj")
    with pytest.raises(ValueError, match="Token JWT inválido"):
        s.auth("not-a-jwt")


def test_auth_define_header_authorization():
    s = jus.scraper("pdpj")
    assert "Authorization" not in s.session.headers
    s.auth(FAKE_TOKEN)
    assert s.session.headers["Authorization"] == f"Bearer {FAKE_TOKEN}"


# Chave HMAC de 32+ bytes: abaixo disso o PyJWT emite InsecureKeyLengthWarning,
# que o ``filterwarnings = ["error"]`` converte em falha. A assinatura nao e
# verificada pelo ``auth``, entao a chave nao afeta o contrato.
_HMAC_KEY = "0123456789abcdef0123456789abcdef-test"


def test_auth_token_expirado_raises_valueerror():
    """Token vencido e recusado no ``auth``.

    Com ``verify_signature=False`` o PyJWT desliga tambem ``verify_exp``;
    sem religa-lo, o token vencido era aceito e so falhava na primeira
    chamada a API (#351).
    """
    s = jus.scraper("pdpj")
    expirado = jwt.encode({"sub": "tester", "exp": 0}, _HMAC_KEY, algorithm="HS256")

    with pytest.raises(ValueError, match="Token JWT expirado"):
        s.auth(expirado)
    assert s.token is None
    assert "Authorization" not in s.session.headers


def test_construtor_com_token_expirado_raises_valueerror():
    expirado = jwt.encode({"sub": "tester", "exp": 0}, _HMAC_KEY, algorithm="HS256")

    with pytest.raises(ValueError, match="Token JWT expirado"):
        jus.scraper("pdpj", token=expirado)


def test_auth_token_sem_exp_e_aceito():
    """Mesmo contrato do JusBR: o PyJWT so confere ``exp`` quando o claim existe."""
    s = jus.scraper("pdpj")
    sem_exp = jwt.encode({"sub": "tester"}, _HMAC_KEY, algorithm="HS256")

    assert s.auth(sem_exp) is True
    assert s.token == sem_exp
    assert s.session.headers["Authorization"] == f"Bearer {sem_exp}"


@pytest.mark.parametrize(
    "recusado",
    [jwt.encode({"sub": "tester", "exp": 0}, _HMAC_KEY, algorithm="HS256"), "not-a-jwt"],
    ids=["vencido", "malformado"],
)
def test_auth_que_falha_mantem_o_token_anterior(recusado):
    """Quem chamou recebeu o erro; o token anterior segue valendo até o 401."""
    s = jus.scraper("pdpj")
    s.auth(FAKE_TOKEN)
    auth_anterior = s.session.auth

    with pytest.raises(ValueError, match="Token JWT"):
        s.auth(recusado)

    assert s.token == FAKE_TOKEN
    assert s.session.headers["Authorization"] == f"Bearer {FAKE_TOKEN}"
    # Quem põe o Authorization enviado é o AuthPdpj em session.auth.
    assert s.session.auth is auth_anterior


# ---------------------------------------------------------------------
# parse module: testes granulares (sem rede)
# ---------------------------------------------------------------------

def test_build_processo_row_extrai_top_level_e_mantem_detalhes_completos():
    sample = json.loads(load_sample("pdpj", "cpopg/processo_encontrado.json"))[0]
    row = build_processo_row(sample, "10029886420194014100")
    assert row["processo"] == "10029886420194014100"
    assert row["sigla_tribunal"] == sample["siglaTribunal"]
    assert row["detalhes"] is sample


def test_build_documento_rows_achata_arquivo_e_tipo():
    sample = json.loads(load_sample("pdpj", "documentos/lista_normal.json"))
    rows = build_documento_rows(sample, "10029886420194014100")
    assert len(rows) == len(sample["documentos"])
    primeiro = rows[0]
    assert primeiro["arquivo_id"] is not None
    assert primeiro["tipo_codigo"] is not None


def test_build_movimento_rows_achata_classe_e_tipo():
    sample = json.loads(load_sample("pdpj", "movimentos/lista_normal.json"))
    rows = build_movimento_rows(sample, "10029886420194014100")
    assert len(rows) == len(sample["movimentos"])
    assert all("classe_codigo" in r for r in rows)


def test_build_parte_rows_extrai_documento_principal():
    sample = json.loads(load_sample("pdpj", "partes/lista_normal.json"))
    rows = build_parte_rows(sample, "10029886420194014100")
    assert all("documento_numero" in r for r in rows)


def test_parse_pesquisa_response_extrai_search_after():
    sample = json.loads(load_sample("pdpj", "pesquisa/single_page.json"))
    rows, search_after, total = parse_pesquisa_response(sample)
    assert len(rows) == 1
    assert search_after == sample["searchAfter"]
    assert total == sample["total"]


def test_parse_pesquisa_response_lida_com_none():
    rows, search_after, total = parse_pesquisa_response(None)
    assert rows == []
    assert search_after is None
    assert total is None


def test_query_param_map_cobre_todos_os_filtros():
    """Filtro fora do mapa iria a API em snake_case, que ela ignora sem erro."""
    # InputContarPdpj aceita um subconjunto destes campos.
    filtros = set(InputPesquisaPdpj.model_fields) - {"paginas", "itens_por_pagina"}
    assert filtros - set(_QUERY_PARAM_MAP) == set()


def test_to_query_params_filtra_none_e_serializa_lista():
    params = _to_query_params({
        "numero_processo": "10029886420194014100",
        "id_orgao_julgador": ["12345", "67890"],
        "tribunal": None,
    })
    assert params == {
        "numeroProcesso": "10029886420194014100",
        "idOrgaoJulgador": "12345,67890",
    }


@pytest.mark.parametrize(
    ("montar", "chave"),
    [
        (build_documento_rows, "documentos"),
        (build_movimento_rows, "movimentos"),
        (build_parte_rows, "partes"),
    ],
    ids=["documentos", "movimentos", "partes"],
)
def test_item_que_nao_e_objeto_e_pulado(montar, chave):
    """O ``fetch_*`` confere só o objeto do topo; item fora de forma na lista não vira linha."""
    rows = montar({"numeroProcesso": "N", chave: ["texto", None, {"id": "a"}]}, "10029886420194014100")
    assert len(rows) == 1
    assert rows[0]["processo"] == "10029886420194014100"


def test_parse_pesquisa_response_pula_item_que_nao_e_objeto():
    rows, _search_after, _total = parse_pesquisa_response(
        {"content": [42, {"numeroProcesso": "N", "id": "a"}], "searchAfter": None, "total": 1}
    )
    assert [row["id"] for row in rows] == ["a"]


@responses.activate
def test_pagina_vazia_com_o_mesmo_cursor_encerra_a_coleta():
    """A página seguinte à última sem processos encerra a coleta, mesmo devolvendo o cursor que recebeu."""
    pagina = json.loads(load_sample("pdpj", "pesquisa/single_page.json"))
    responses.add(responses.GET, f"{BASE_URL}/processos", json=pagina, status=200)
    responses.add(responses.GET, f"{BASE_URL}/processos", json={**pagina, "content": []}, status=200)

    df = _mk_scraper().pesquisa(tribunal="TRF1")

    assert len(df) == len(pagina["content"])
    assert len(responses.calls) == 2


@responses.activate
def test_pagina_que_repete_a_anterior_levanta():
    """O cursor que não avança devolve a mesma página (sample real): sem ``paginas``, a coleta não terminaria."""
    sample = load_sample("pdpj", "pesquisa/single_page.json")
    for _ in range(2):
        responses.add(responses.GET, f"{BASE_URL}/processos", body=sample, status=200,
                      content_type="application/json")

    with pytest.raises(ColetaParcialError, match="página 2 da busca devolveu o mesmo cursor") as erro:
        _mk_scraper().pesquisa(tribunal="TRF1", paginas=[1, 2])

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert erro.value.__cause__.pagina == 2
    assert len(responses.calls) == 2
