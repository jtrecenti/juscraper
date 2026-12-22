"""Testa ``DatajudScraper.contar_processos`` — contagem sem download.

A intenção do método é a análise de viabilidade: descobrir o volume de
processos para um conjunto de filtros antes de pagar uma raspagem completa.
A implementação reutiliza o mesmo schema e a mesma lógica de resolução de
alias do ``listar_processos``, apenas trocando o payload por
``size=0 + track_total_hits=True``.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
import requests
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.aggregators.datajud import client as datajud_client
from juscraper.core.exceptions import CredencialRecusadaError, InvalidJSONResponseError, RetryExhaustedError

pytestmark = pytest.mark.usefixtures("pausas")  # o relógio do intervalo parado, sem dormir

CNJ_TJSP = "0000001-02.2024.8.26.0100"
CNJ_TJRS = "0000001-02.2024.8.21.0001"
CNJ_TJRJ = "0000001-02.2024.8.19.0001"
URL_API = "https://api-publica.datajud.cnj.jus.br"


@pytest.fixture
def captured_payloads(monkeypatch):
    """Intercepta ``call_datajud_api`` e devolve uma resposta sintética."""
    payloads = []

    def fake_call(*, scraper, alias, query_payload):  # noqa: ARG001 - imita a assinatura keyword-only de call_datajud_api
        payloads.append({"alias": alias, "payload": query_payload})
        return {"hits": {"total": {"value": 12345, "relation": "eq"}, "hits": []}}

    monkeypatch.setattr(datajud_client, "call_datajud_api", fake_call)
    return payloads


class TestPayloadShape:
    """O payload de contagem precisa ser ``size=0 + track_total_hits``.

    Sem ``sort`` (não há paginação), sem ``_source`` (não há doc baixado).
    """

    def test_payload_size_zero_e_track_total_hits(self, captured_payloads):
        scraper = jus.scraper("datajud")
        scraper.contar_processos(tribunal="TJSP", ano_ajuizamento=2023)

        assert len(captured_payloads) == 1
        payload = captured_payloads[0]["payload"]
        assert payload["size"] == 0
        assert payload["track_total_hits"] is True
        assert "sort" not in payload
        assert "_source" not in payload

    def test_payload_sem_filtros_eh_match_all(self, captured_payloads):
        scraper = jus.scraper("datajud")
        scraper.contar_processos(tribunal="TJSP")

        payload = captured_payloads[0]["payload"]
        assert payload["query"] == {"match_all": {}}

    def test_payload_combina_classe_e_assunto(self, captured_payloads):
        scraper = jus.scraper("datajud")
        scraper.contar_processos(
            tribunal="TJSP", classe="436", assunto=["7780", "1127"]
        )

        payload = captured_payloads[0]["payload"]
        must = payload["query"]["bool"]["must"]
        assert {"match": {"classe.codigo": "436"}} in must
        # Chave do payload Elasticsearch fica "assuntos.codigo" (backend);
        # parametro Python e "assunto" (singular, refs #232).
        assert {"terms": {"assuntos.codigo": ["7780", "1127"]}} in must

    def test_payload_ano_ajuizamento_dual_range(self, captured_payloads):
        """Igual ao ``listar_processos``: range ISO + compacto OR-ed."""
        scraper = jus.scraper("datajud")
        scraper.contar_processos(tribunal="TJSP", ano_ajuizamento=2023)

        payload = captured_payloads[0]["payload"]
        must = payload["query"]["bool"]["must"]
        ano_clause = next(c for c in must if "bool" in c)
        shoulds = ano_clause["bool"]["should"]
        assert any(s["range"]["dataAjuizamento"]["gte"] == "2023-01-01" for s in shoulds)
        assert any(s["range"]["dataAjuizamento"]["gte"] == "20230101000000" for s in shoulds)


class TestReturnShape:
    @pytest.mark.usefixtures("captured_payloads")
    def test_dataframe_uma_linha_por_tribunal(self):
        scraper = jus.scraper("datajud")
        df = scraper.contar_processos(tribunal="TJSP", ano_ajuizamento=2023)

        assert isinstance(df, pd.DataFrame)
        assert list(df.columns) == ["tribunal", "alias", "count", "relation", "error"]
        assert len(df) == 1
        row = df.iloc[0]
        assert row["tribunal"] == "TJSP"
        assert row["alias"] == "api_publica_tjsp"
        assert row["count"] == 12345
        assert row["relation"] == "eq"
        assert row["error"] is None

    def test_falha_de_rede_vira_erro_na_linha(self, monkeypatch):
        """Quando ``call_datajud_api`` levanta, a falha vira erro na linha.

        A linha carrega ``count=<NA>`` e ``error`` com o status HTTP — análise
        por tribunal continua mesmo com falha em um.
        """

        def fake_call(*, scraper, alias, query_payload):  # noqa: ARG001 - imita a assinatura keyword-only de call_datajud_api
            resposta = requests.Response()
            resposta.status_code = 404
            raise requests.HTTPError("404 Client Error", response=resposta)

        monkeypatch.setattr(datajud_client, "call_datajud_api", fake_call)

        scraper = jus.scraper("datajud")
        df = scraper.contar_processos(tribunal="TJSP")

        assert len(df) == 1
        row = df.iloc[0]
        assert row["tribunal"] == "TJSP"
        assert row["alias"] == "api_publica_tjsp"
        assert row["count"] is pd.NA
        assert row["error"] == "http_404"
        assert row["relation"] is None

    @pytest.mark.parametrize(
        ("erro", "esperado"),
        [
            (RetryExhaustedError(status_code=429, attempts=3), "retry_esgotado_429"),
            (requests.ReadTimeout("lento"), "timeout"),
            (requests.ConnectTimeout("sem rota"), "conexao"),
            (requests.ConnectionError("recusada"), "conexao"),
            # Um 200 que não é JSON; antes saía ``"JSONDecodeError: Expecting value: ..."``.
            (InvalidJSONResponseError("https://api/_search", 200, 1, "text/html", "<html>"), "json_invalido"),
            # Fora do vocabulário de ``motivo_falha``: classe e mensagem.
            (requests.TooManyRedirects("laço"), "resposta_inesperada"),
        ],
    )
    def test_coluna_error_usa_o_vocabulario_de_motivo_falha(self, monkeypatch, erro, esperado):
        def fake_call(*, scraper, alias, query_payload):  # noqa: ARG001 - imita a assinatura keyword-only de call_datajud_api
            raise erro

        monkeypatch.setattr(datajud_client, "call_datajud_api", fake_call)

        row = jus.scraper("datajud").contar_processos(tribunal="TJSP").iloc[0]

        assert row["count"] is pd.NA
        assert row["error"] == esperado

    def test_count_fica_inteiro_quando_outra_linha_falha(self, monkeypatch):
        """Com ``None`` misturado a ``int``, ``count`` virava float (``12345.0``)."""
        respostas = iter([
            {"hits": {"total": {"value": 12345, "relation": "eq"}}},
            requests.ReadTimeout("lento"),
        ])

        def fake_call(*, scraper, alias, query_payload):  # noqa: ARG001 - imita a assinatura keyword-only de call_datajud_api
            resposta = next(respostas)
            if isinstance(resposta, Exception):
                raise resposta
            return resposta

        monkeypatch.setattr(datajud_client, "call_datajud_api", fake_call)

        df = jus.scraper("datajud").contar_processos(numero_processo=[CNJ_TJSP, CNJ_TJRS])

        assert df["count"].dtype == "Int64"
        assert df["count"].tolist() == [12345, pd.NA]
        assert df["error"].tolist() == [None, "timeout"]

    def test_401_interrompe_a_contagem_com_as_falhas_anteriores(self, monkeypatch, pausas):
        """Chave inválida vale para todos os tribunais: propaga, como no JusBR e na PDPJ.

        Antes, cada tribunal virava uma linha ``http_401``, com a pausa entre
        eles, e um lote grande com a chave errada demorava sem necessidade.
        """
        resposta_401 = requests.Response()
        resposta_401.status_code = 401
        lento = requests.ReadTimeout("lento")
        lento.add_note("Nota do timeout.")
        erros = iter([lento, CredencialRecusadaError("401", response=resposta_401)])
        consultados: list[str] = []

        def fake_call(*, scraper, alias, query_payload):  # noqa: ARG001 - imita a assinatura keyword-only de call_datajud_api
            consultados.append(alias)
            raise next(erros)

        monkeypatch.setattr(datajud_client, "call_datajud_api", fake_call)

        with pytest.raises(requests.HTTPError) as info:
            jus.scraper("datajud").contar_processos(numero_processo=[CNJ_TJSP, CNJ_TJRS, CNJ_TJRJ])

        assert info.value.response.status_code == 401
        assert consultados == ["api_publica_tjsp", "api_publica_tjrs"]
        # A falha anterior entra pela exceção (descrever_erro, com as notas), e não pelo motivo da coluna error.
        assert info.value.__notes__[0] == (
            "Antes do 401, 1 contagem(ns) de tribunal falharam. "
            "Falhas: api_publica_tjsp: ReadTimeout('lento') Nota do timeout."
        )
        assert len(info.value.__notes__) == 2  # a segunda, sobre a chave, em test_falhas_http.py
        assert len(pausas) == 1

    @responses.activate
    @pytest.mark.parametrize(
        "corpo",
        [
            pytest.param([], id="lista"),
            pytest.param({}, id="hits-ausente"),
            pytest.param({"hits": []}, id="hits-lista"),
            pytest.param({"hits": {"total": 5}}, id="total-inteiro"),
            pytest.param({"hits": {"total": {}}}, id="total-vazio"),
            pytest.param({"hits": {"total": {"value": None, "relation": "eq"}}}, id="value-nulo"),
            pytest.param({"hits": {"total": {"value": "n/a", "relation": "eq"}}}, id="value-texto"),
            pytest.param({"hits": {"total": {"value": True, "relation": "eq"}}}, id="value-bool"),
            pytest.param({"hits": {"total": {"value": 7, "relation": None}}}, id="relation-nula"),
        ],
    )
    def test_resposta_200_fora_do_formato_vira_json_invalido_na_linha(self, corpo):
        """Antes levantava ``AttributeError`` (ou contava 0) e perdia a contagem do TJSP (#511).

        O tribunal com a resposta fora do formato vem antes: a contagem segue para o seguinte.
        """
        total_tjsp = {"hits": {"total": {"value": 12345, "relation": "eq"}}}
        responses.add(responses.POST, f"{URL_API}/api_publica_tjrs/_search", json=corpo)
        responses.add(responses.POST, f"{URL_API}/api_publica_tjsp/_search", json=total_tjsp)

        df = jus.scraper("datajud").contar_processos(numero_processo=[CNJ_TJRS, CNJ_TJSP])

        assert df["tribunal"].tolist() == ["TJRS", "TJSP"]
        assert df["alias"].tolist() == ["api_publica_tjrs", "api_publica_tjsp"]
        assert df["count"].tolist() == [pd.NA, 12345]
        assert df["relation"].tolist() == [None, "eq"]
        assert df["error"].tolist() == ["json_invalido", None]

    def test_relation_gte_quando_truncado(self, monkeypatch):
        def fake_call(*, scraper, alias, query_payload):  # noqa: ARG001 - imita a assinatura keyword-only de call_datajud_api
            return {"hits": {"total": {"value": 10000, "relation": "gte"}}}

        monkeypatch.setattr(datajud_client, "call_datajud_api", fake_call)

        scraper = jus.scraper("datajud")
        df = scraper.contar_processos(tribunal="TJSP")
        assert df.iloc[0]["relation"] == "gte"
        assert df.iloc[0]["count"] == 10000


class TestFiltrosNovos176:
    """``contar_processos`` ganha paridade com `listar_processos` no escopo de #176.

    Filtros: `data_ajuizamento_*`, `tipos_movimentacao`, `movimentos_codigo`,
    `orgao_julgador`, `query`. Validacao e construcao de payload reusam a
    mesma logica do `listar`.
    """

    def test_data_ajuizamento_inicio_fim_propaga(self, captured_payloads):
        scraper = jus.scraper("datajud")
        scraper.contar_processos(
            tribunal="TJSP",
            data_ajuizamento_inicio="2024-01-01",
            data_ajuizamento_fim="2024-03-31",
        )

        must = captured_payloads[0]["payload"]["query"]["bool"]["must"]
        bool_clause = must[0]["bool"]
        shoulds = bool_clause["should"]
        assert any(
            s["range"]["dataAjuizamento"].get("gte") == "2024-01-01" for s in shoulds
        )
        assert any(
            s["range"]["dataAjuizamento"].get("gte") == "20240101000000" for s in shoulds
        )

    def test_tipos_movimentacao_resolve_codigos_no_terms(self, captured_payloads):
        scraper = jus.scraper("datajud")
        scraper.contar_processos(tribunal="TJSP", tipos_movimentacao=["decisao"])

        must = captured_payloads[0]["payload"]["query"]["bool"]["must"]
        terms_clause = next(c for c in must if "terms" in c and "movimentos.codigo" in c["terms"])
        assert isinstance(terms_clause["terms"]["movimentos.codigo"], list)
        assert len(terms_clause["terms"]["movimentos.codigo"]) > 0

    def test_movimentos_codigo_propaga(self, captured_payloads):
        scraper = jus.scraper("datajud")
        scraper.contar_processos(tribunal="TJSP", movimentos_codigo=[193, 442])

        must = captured_payloads[0]["payload"]["query"]["bool"]["must"]
        assert {"terms": {"movimentos.codigo": [193, 442]}} in must

    def test_orgao_julgador_propaga(self, captured_payloads):
        scraper = jus.scraper("datajud")
        # Órgão real do índice do TJRR (sonda de 18/12/2026).
        scraper.contar_processos(tribunal="TJRR", orgao_julgador="VARA DA FAZENDA PÚBLICA")

        must = captured_payloads[0]["payload"]["query"]["bool"]["must"]
        assert {"match_phrase": {"orgaoJulgador.nome": "VARA DA FAZENDA PÚBLICA"}} in must

    def test_query_override_propaga(self, captured_payloads):
        custom = {
            "bool": {
                "must_not": [{"exists": {"field": "orgaoJulgador.nome"}}],
            }
        }
        scraper = jus.scraper("datajud")
        scraper.contar_processos(tribunal="TJSP", query=custom)

        payload = captured_payloads[0]["payload"]
        assert payload["query"] == custom
        assert payload["size"] == 0
        assert payload["track_total_hits"] is True

    def test_query_exclusivo_com_filtros_amigaveis(self):
        scraper = jus.scraper("datajud")
        with pytest.raises(Exception, match="mutuamente exclusivo"):
            scraper.contar_processos(
                tribunal="TJSP",
                query={"match_all": {}},
                ano_ajuizamento=2024,
            )

    def test_data_ajuizamento_aceita_data_br_e_date(self, captured_payloads):
        """O mesmo caminho do ``listar``: ``DD/MM/AAAA`` e ``date`` vão em ISO ao ``range``."""
        jus.scraper("datajud").contar_processos(
            tribunal="TJSP",
            data_ajuizamento_inicio="01/01/2024",
            data_ajuizamento_fim=date(2024, 3, 31),
        )

        shoulds = captured_payloads[0]["payload"]["query"]["bool"]["must"][0]["bool"]["should"]
        intervalos = [s["range"]["dataAjuizamento"] for s in shoulds]
        assert {i["gte"] for i in intervalos} == {"2024-01-01", "20240101000000"}
        assert any(i["lte"].startswith("2024-03-31") for i in intervalos)

    def test_data_ajuizamento_fim_sozinho_ilegivel_levanta(self, captured_payloads):
        with pytest.raises(ValueError, match="'data_ajuizamento_fim' inválida"):
            jus.scraper("datajud").contar_processos(tribunal="TJSP", data_ajuizamento_fim="31/02/2024")
        assert captured_payloads == []

    def test_data_e_ano_excluem(self):
        scraper = jus.scraper("datajud")
        with pytest.raises(Exception, match="mutuamente exclusivos"):
            scraper.contar_processos(
                tribunal="TJSP",
                ano_ajuizamento=2024,
                data_ajuizamento_inicio="2024-01-01",
            )


class TestCoercaoTipos217:
    """Issue #217: coercao de tipos de ``assunto`` e ``movimentos_codigo``.

    ``assunto`` aceita int (codigos TPU sao inteiros); ``movimentos_codigo``
    aceita str (vindo de planilha/CSV). Smoke test confirmando que o validator
    do schema tambem roda em ``contar_processos``, nao so em ``listar_processos``.
    """

    def test_assunto_aceita_int(self, captured_payloads):
        scraper = jus.scraper("datajud")
        scraper.contar_processos(tribunal="TJMG", assunto=[12503])

        must = captured_payloads[0]["payload"]["query"]["bool"]["must"]
        # Chave Elasticsearch fica "assuntos.codigo" (backend); param Python
        # e "assunto". Refs #232.
        assert {"terms": {"assuntos.codigo": ["12503"]}} in must

    def test_movimentos_codigo_aceita_str(self, captured_payloads):
        scraper = jus.scraper("datajud")
        scraper.contar_processos(tribunal="TJSP", movimentos_codigo=["246"])

        must = captured_payloads[0]["payload"]["query"]["bool"]["must"]
        assert {"terms": {"movimentos.codigo": [246]}} in must


class TestExtraKwargs:
    def test_kwarg_desconhecido_levanta_typeerror(self):
        scraper = jus.scraper("datajud")
        with pytest.raises(TypeError, match="contar_processos"):
            scraper.contar_processos(tribunal="TJSP", parametro_inventado=1)

    def test_paginacao_nao_e_aceita(self):
        """``contar_processos`` não pagina.

        ``paginas``/``tamanho_pagina``/``mostrar_movs`` viram TypeError.
        (Sinaliza ao usuário que o método certo pra paginação é
        ``listar_processos``.)
        """
        scraper = jus.scraper("datajud")
        for kwarg in ("paginas", "tamanho_pagina", "mostrar_movs"):
            with pytest.raises(TypeError, match="contar_processos"):
                scraper.contar_processos(tribunal="TJSP", **{kwarg: 1})

    def test_sem_tribunal_nem_numero_processo_levanta_validationerror(self, mocker):
        scraper = jus.scraper("datajud")
        pedido = mocker.patch.object(scraper, "_request_with_retry")
        with pytest.raises(ValidationError, match=r"tribunal.*numero_processo"):
            scraper.contar_processos(ano_ajuizamento=2023)
        pedido.assert_not_called()


class TestMultiplosTribunais:
    """Lista de CNJs de tribunais diferentes: uma linha por tribunal.

    Quando a entrada é uma lista de CNJs de tribunais diferentes, o
    DataFrame resultante traz uma linha por tribunal — facilitando a
    análise de viabilidade transversal.
    """

    def test_lista_de_cnjs_de_tribunais_diferentes(self, monkeypatch):
        chamadas = []

        def fake_call(*, scraper, alias, query_payload):  # noqa: ARG001 - imita a assinatura keyword-only de call_datajud_api
            chamadas.append((alias, query_payload["query"]))
            return {
                "hits": {"total": {"value": len(alias), "relation": "eq"}, "hits": []}
            }

        monkeypatch.setattr(datajud_client, "call_datajud_api", fake_call)

        scraper = jus.scraper("datajud")
        # 1 CNJ TJAC + 1 CNJ TJSP — devem virar 2 chamadas, 2 linhas no df
        cnj_tjac = "00033258820148010001"  # id_justica=8, id_tribunal=01 → TJAC
        cnj_tjsp = "01234567820238260001"  # id_justica=8, id_tribunal=26 → TJSP
        df = scraper.contar_processos(numero_processo=[cnj_tjac, cnj_tjsp])

        # Cada tribunal conta só os seus CNJs.
        assert chamadas == [
            ("api_publica_tjac", {"bool": {"must": [{"terms": {"numeroProcesso": [cnj_tjac]}}]}}),
            ("api_publica_tjsp", {"bool": {"must": [{"terms": {"numeroProcesso": [cnj_tjsp]}}]}}),
        ]
        assert df["tribunal"].tolist() == ["TJAC", "TJSP"]
        assert df["alias"].tolist() == ["api_publica_tjac", "api_publica_tjsp"]

    def test_pausa_entre_tribunais_inclusive_depois_de_falha(self, monkeypatch, pausas):
        eventos: list[tuple[str, list[float]]] = []  # cada tribunal, com as pausas feitas antes dele

        def fake_call(*, scraper, alias, query_payload):  # noqa: ARG001 - imita a assinatura keyword-only de call_datajud_api
            eventos.append((alias, list(pausas)))
            if alias == "api_publica_tjac":
                raise requests.ConnectionError("recusada")
            return {"hits": {"total": {"value": 1, "relation": "eq"}, "hits": []}}

        monkeypatch.setattr(datajud_client, "call_datajud_api", fake_call)

        jus.scraper("datajud", sleep_time=0.7).contar_processos(
            numero_processo=["00033258820148010001", "01234567820238260001"],
        )

        # A pausa vem antes do tribunal seguinte, também depois do que falhou,
        # e não há pausa depois do último.
        assert eventos == [("api_publica_tjac", []), ("api_publica_tjsp", [0.7])]
        assert pausas == [0.7]
