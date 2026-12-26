"""Contratos offline para o agregador PDPJ.

Cada teste mocka o endpoint REST GET correspondente via :mod:`responses`
e valida o shape do DataFrame produzido. Os samples vivem em
``tests/pdpj/samples/`` e foram capturados contra a API real
(``api-processo-integracao.data-lake.pdpj.jus.br``) com um JWT valido.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.aggregators.pdpj.download import _QUERY_PARAM_MAP, BASE_URL, _to_query_params
from juscraper.aggregators.pdpj.parse import (
    build_documento_rows,
    build_movimento_rows,
    build_parte_rows,
    build_processo_row,
    parse_pesquisa_response,
)
from juscraper.aggregators.pdpj.schemas import InputPesquisaPdpj
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from tests._helpers import (
    assert_unknown_kwarg_raises,
    jwt_de_teste,
    load_sample,
    params_enviados,
    relogio_do_intervalo,
)
from tests.pdpj._raspador import FAKE_TOKEN, _mk_scraper

#: Processo dos samples, como a API o pesquisa e como ela o formata.
CNJ = "10029886420194014100"
NUMERO_PROCESSO = "1002988-64.2019.4.01.4100"


# ---------------------------------------------------------------------
# existe
# ---------------------------------------------------------------------

@responses.activate
def test_existe_str_returns_bool():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/10029886420194014100/existe",
        body=load_sample("pdpj", "existe/true.json"),
        status=200,
        content_type="application/json",
    )
    out = _mk_scraper().existe("10029886420194014100")
    assert out is True


@responses.activate
def test_existe_list_returns_dataframe():
    for cnj, sample in [
        ("10029886420194014100", "existe/true.json"),
        ("00000000000000000000", "existe/false.json"),
    ]:
        responses.add(
            responses.GET,
            f"{BASE_URL}/processos/{cnj}/existe",
            body=load_sample("pdpj", sample), status=200, content_type="application/json",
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
    assert row["processo"] == NUMERO_PROCESSO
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
    with pytest.warns(UserWarning, match="processo 0000000-00.0000.0.00.0000: nao_encontrado"):
        df = _mk_scraper().cpopg("00000000000000000000")
    assert len(df) == 1
    assert df.iloc[0]["motivo_falha"] == "nao_encontrado"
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
    assert df.iloc[0]["processo"] == NUMERO_PROCESSO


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
        # Querystring exata: o filtro e o tamanho da página, sem ``paginas`` nem nome interno.
        match=[query_param_matcher({"numeroProcesso": CNJ, "maxElementsSize": "100"})],
    )
    df = _mk_scraper().pesquisa(numero_processo=CNJ, paginas=1)
    assert df["processo"].tolist() == [NUMERO_PROCESSO]


@responses.activate
def test_pesquisa_envia_itens_por_pagina_como_max_elements_size():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos",
        json={"total": 0, "content": [], "searchAfter": None},
        status=200,
        match=[query_param_matcher({"tribunal": "TRF1", "maxElementsSize": "20"})],
    )
    _mk_scraper().pesquisa(tribunal="TRF1", itens_por_pagina=20, paginas=1)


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
    # Cada página leva o cursor da anterior como CSV ``timestamp,id``; a primeira vai sem cursor.
    cursores = [params_enviados(call.request).get("searchAfter") for call in responses.calls]
    timestamp, id_processo = pagina["searchAfter"]
    assert cursores == [None, *(f"{timestamp},{id_processo}-{n}" for n in range(6))]


@responses.activate
def test_pesquisa_pausa_de_sleep_time_entre_as_paginas_do_cursor(mocker):
    """Três páginas do cursor, duas pausas: a primeira não espera, e a do fim do cursor não espera depois."""
    pausas = relogio_do_intervalo(mocker)
    pagina = json.loads(load_sample("pdpj", "pesquisa/single_page.json"))
    for n in range(3):
        conteudo = [{**processo, "id": f"{processo['id']}-{n}"} for processo in pagina["content"]]
        cursor = None if n == 2 else ["1700000000000", f"cursor-{n}"]
        responses.add(
            responses.GET, f"{BASE_URL}/processos", json={**pagina, "content": conteudo, "searchAfter": cursor},
            status=200,
        )
    raspador = jus.scraper("pdpj", sleep_time=0.25)
    raspador.auth(FAKE_TOKEN)

    df = raspador.pesquisa(tribunal="TRF1")

    assert len(responses.calls) == 3
    assert len(df) == 3 * len(pagina["content"])
    assert pausas == [0.25, 0.25]


@pytest.mark.parametrize("paginas", [True, [True], [1, True]])
def test_input_pesquisa_rejeita_paginas_bool(paginas):
    """Usado direto, o schema nao coage ``True`` para a pagina 1."""
    with pytest.raises(ValidationError, match="paginas"):
        InputPesquisaPdpj(paginas=paginas)


@responses.activate
def test_pesquisa_kwarg_desconhecido_raises_typeerror():
    s = _mk_scraper()
    assert_unknown_kwarg_raises(s.pesquisa, "parametro_inventado", rotulo="PdpjScraper.pesquisa()", paginas=1)


@pytest.mark.parametrize("metodo", ["pesquisa", "contar"])
def test_kwarg_com_erro_de_digitacao_sugere_o_nome_certo(metodo):
    with pytest.raises(TypeError, match=r"'numero_processso' \(você quis dizer 'numero_processo'\?\)"):
        getattr(_mk_scraper(), metodo)(numero_processso=CNJ)


@responses.activate
def test_contar_returns_int():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos:contar",
        body=load_sample("pdpj", "contar/total_1.json"),
        status=200,
        content_type="application/json",
        match=[query_param_matcher({"numeroProcesso": CNJ})],
    )
    total = _mk_scraper().contar(numero_processo=CNJ)
    assert type(total) is int
    assert total == 1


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


@responses.activate
@pytest.mark.parametrize(("metodo", "rota"), [("pesquisa", "processos"), ("contar", "processos:contar")])
def test_cpf_representante_vai_como_cpfRepresentante(metodo, rota):
    """``cpf_representante`` vira ``cpfRepresentante`` na ``pesquisa`` e no ``contar``."""
    responses.add(
        responses.GET,
        f"{BASE_URL}/{rota}",
        json={"total": 0, "content": [], "searchAfter": None} if metodo == "pesquisa" else 0,
        status=200,
    )
    getattr(_mk_scraper(), metodo)(cpf_representante="111.111.111-11")
    assert len(responses.calls) == 1
    enviados = params_enviados(responses.calls[0].request)
    enviados.pop("maxElementsSize", None)
    assert enviados == {"cpfRepresentante": "111.111.111-11"}


@pytest.mark.parametrize("filtro", ["fase", "situacao_atual", "tipo_operacao"])
def test_contar_rejeita_filtros_so_da_pesquisa(filtro):
    """Motivo no comentario de ``InputContarPdpj``."""
    assert_unknown_kwarg_raises(_mk_scraper().contar, filtro, rotulo="PdpjScraper.contar()")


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


def test_auth_token_expirado_raises_valueerror():
    """Token vencido e recusado no ``auth``.

    Com ``verify_signature=False`` o PyJWT desliga tambem ``verify_exp``;
    sem religa-lo, o token vencido era aceito e so falhava na primeira
    chamada a API (#351).
    """
    s = jus.scraper("pdpj")
    expirado = jwt_de_teste(exp=0)

    with pytest.raises(ValueError, match="Token JWT expirado"):
        s.auth(expirado)
    assert s.token is None
    assert "Authorization" not in s.session.headers


def test_construtor_com_token_expirado_raises_valueerror():
    expirado = jwt_de_teste(exp=0)

    with pytest.raises(ValueError, match="Token JWT expirado"):
        jus.scraper("pdpj", token=expirado)


def test_auth_token_sem_exp_e_aceito():
    """Mesmo contrato do JusBR: o PyJWT so confere ``exp`` quando o claim existe."""
    s = jus.scraper("pdpj")
    sem_exp = jwt_de_teste(exp=None)

    assert s.auth(sem_exp) is True
    assert s.token == sem_exp
    assert s.session.headers["Authorization"] == f"Bearer {sem_exp}"


@pytest.mark.parametrize(
    "recusado",
    [jwt_de_teste(exp=0), "not-a-jwt"],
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
    row = build_processo_row(sample, CNJ)
    assert row == {
        "processo": CNJ,
        "numero_processo": NUMERO_PROCESSO,
        "id": "10029886420194014100",
        "sigla_tribunal": "TRF1",
        "segmento_justica": "JUSTICA_FEDERAL",
        "nivel_sigilo": 0,
        "data_atualizacao": date(2026, 4, 28),
        "data_hora_atualizacao": datetime.fromisoformat("2026-04-28T04:11:48.852000"),
        "detalhes": sample,
    }
    assert row["detalhes"] is sample


def test_build_documento_rows_achata_arquivo_e_tipo():
    sample = json.loads(load_sample("pdpj", "documentos/lista_normal.json"))
    rows = build_documento_rows(sample, CNJ)
    assert len(rows) == len(sample["documentos"]) == 2
    assert rows[1] == {
        "processo": CNJ,
        "numero_processo": NUMERO_PROCESSO,
        "id_documento": "d5b2fe52-8747-59c8-9953-8f320971a492",
        "id_codex": 5960188812,
        "id_origem": "68993546",
        "sequencia": 8,
        "data_juntada": date(2019, 7, 17),
        "data_hora_juntada": datetime.fromisoformat("2019-07-17T09:32:26.372000"),
        "nome": "[REDIGIDO]",
        "nivel_sigilo": "PUBLICO",
        "tipo_codigo": 404,
        "tipo_nome": "[REDIGIDO]",
        "arquivo_id": "357f60d9-8094-52e0-bf4d-02f2fe139c1c",
        "arquivo_tipo": "TEXT_HTML",
        "arquivo_tamanho": 46442,
        "arquivo_tamanho_texto": 3747,
        "arquivo_paginas": 1,
        "_raw": sample["documentos"][1],
    }


def test_build_movimento_rows_achata_classe_e_tipo():
    sample = json.loads(load_sample("pdpj", "movimentos/lista_normal.json"))
    rows = build_movimento_rows(sample, CNJ)
    assert len(rows) == len(sample["movimentos"]) == 13
    assert rows[0] == {
        "processo": CNJ,
        "numero_processo": NUMERO_PROCESSO,
        "sequencia": 13,
        "data": date(2020, 4, 22),
        "data_hora": datetime.fromisoformat("2020-04-22T19:28:49.170000"),
        "id_codex": 6829068641,
        "id_origem": "258979860",
        "descricao": "Baixa Definitiva - declaração de competência - órgão vinculado a Tribunal diferente",
        "tipo_id": 22,
        "tipo_nome": "[REDIGIDO]",
        "tipo_hierarquia": "/Serventuário/Distribuidor/Baixa Definitiva",
        "classe_codigo": 7,
        "classe_descricao": "Procedimento Comum Cível",
        "_raw": sample["movimentos"][0],
    }


def test_build_parte_rows_extrai_documento_principal():
    """O primeiro de ``documentosPrincipais`` vira ``documento_*``; a parte com vários CNPJs também."""
    sample = json.loads(load_sample("pdpj", "partes/lista_normal.json"))
    rows = build_parte_rows(sample, CNJ)
    comuns = {"processo": CNJ, "numero_processo": NUMERO_PROCESSO, "situacao": "ATIVO", "nome": "[REDIGIDO]"}
    assert rows == [
        {
            **comuns,
            "polo": "ATIVO",
            "tipo_parte": "AUTOR",
            "tipo_pessoa": "FISICA",
            "documento_numero": "00000000000",
            "documento_tipo": "CPF",
            "_raw": sample["partes"][0],
        },
        {
            **comuns,
            "polo": "PASSIVO",
            "tipo_parte": "RÉU",
            "tipo_pessoa": "JURIDICA",
            "documento_numero": "00000000000000",
            "documento_tipo": "CNPJ",
            "_raw": sample["partes"][1],
        },
    ]


def test_parse_pesquisa_response_extrai_search_after():
    sample = json.loads(load_sample("pdpj", "pesquisa/single_page.json"))
    rows, search_after, total = parse_pesquisa_response(sample)
    assert rows == [{
        "processo": NUMERO_PROCESSO,
        "id": "10029886420194014100",
        "sigla_tribunal": "TRF1",
        "segmento_justica": "JUSTICA_FEDERAL",
        "data_atualizacao": date(2026, 4, 28),
        "data_hora_atualizacao": datetime.fromisoformat("2026-04-28T04:11:48.852000"),
        "data_ultimo_movimento": date(2020, 4, 22),
        "data_hora_ultimo_movimento": datetime.fromisoformat("2020-04-22T19:28:49.170000"),
        "data_primeiro_ajuizamento": date(2019, 7, 10),
        "data_hora_primeiro_ajuizamento": datetime.fromisoformat("2019-07-10T17:26:36.247000"),
        "_raw": sample["content"][0],
    }]
    assert search_after == [1587583729170, "10029886420194014100"]
    assert total == 1


def test_parse_pesquisa_response_lida_com_none():
    rows, search_after, total = parse_pesquisa_response(None)
    assert rows == []
    assert search_after is None
    assert total is None


@pytest.mark.parametrize(
    ("ler", "chave"),
    [
        (build_movimento_rows, "movimentos"),
        (build_parte_rows, "partes"),
        (lambda resposta, _cnj: parse_pesquisa_response(resposta)[0], "content"),
    ],
)
def test_lista_da_resposta_pula_o_que_nao_e_objeto(ler, chave):
    assert [linha["_raw"] for linha in ler({chave: [None, "x", {"id": 1}, [2]]}, CNJ)] == [{"id": 1}]
    vazias: tuple[dict | None, ...] = (None, {}, {chave: None}, {chave: []})
    for vazia in vazias:
        assert ler(vazia, CNJ) == []


def test_query_param_map_cobre_todos_os_filtros():
    """Filtro fora do mapa iria a API em snake_case, que ela ignora sem erro."""
    # InputContarPdpj aceita um subconjunto destes campos.
    filtros = set(InputPesquisaPdpj.model_fields) - {"paginas", "itens_por_pagina", "retomada"}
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
