"""Integridade e recuperação da coleta STF com fonte HTTP offline controlada."""

import json

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts.stf._coleta import bounds_payload, exact_total
from juscraper.courts.stf.download import build_payload
from juscraper.courts.stf.schemas import InputListarDecisoesSTF
from tests._helpers import load_sample
from tests.stf._collection_helpers import Source, filtros, make_rows


@pytest.fixture
def stf():
    return jus.scraper("stf", waf_token="secret-test-token", sleep_time=0)


def manifest(directory):
    return json.loads((directory / "manifest.json").read_text())


def write_manifest(directory, value):
    (directory / "manifest.json").write_text(json.dumps(value))


def data_payloads(source):
    return [body for body in source.payloads if body["size"]]


@pytest.mark.parametrize("total", [0, 10000, 10001])
@responses.activate
def test_cap_exact_over_and_non_divisor(stf, total):
    source = Source(make_rows(total)).install()
    df = stf.listar_decisoes(tamanho_pagina=249)
    assert len(df) == total
    assert all(body["from"] + body["size"] <= 10000 for body in source.payloads)
    if total == 10000:
        assert data_payloads(source)[-1]["size"] == 40
        assert not any("collection_bounds" in body["aggs"] for body in source.payloads)
    if total == 10001:
        assert any("collection_bounds" in body["aggs"] for body in source.payloads)


@responses.activate
def test_closed_disjoint_boundaries_and_empty_middle(stf, monkeypatch):
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    rows = make_rows(4, start="2020-01-01", days=2)
    for index, row in enumerate(rows):
        row["julgamento_data"] = "2020-01-01" if index < 2 else "2020-01-08"
    source = Source(rows).install()
    df = stf.listar_decisoes(data_julgamento_inicio="2020-01-01", data_julgamento_fim="2020-01-08")
    assert set(df.id) == {row["id"] for row in rows}
    assert not any("collection_bounds" in body["aggs"] for body in source.payloads)
    assert all(body["post_filter"]["bool"]["must"][0] == {"term": {"base": "decisoes"}} for body in source.payloads)


@pytest.mark.parametrize("axis", ["julgamento", "publicacao"])
@responses.activate
def test_open_bounds_before_1990_and_missing(stf, monkeypatch, axis):
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    rows = make_rows(5, start="1988-01-01", days=3)
    if axis == "julgamento":
        rows[-1]["julgamento_data"] = None
    source = Source(rows).install()
    filters = {"data_publicacao_fim": "1991-01-01"} if axis == "publicacao" else {}
    df = stf.listar_decisoes(classe="Rcl", **filters)
    assert set(df.id) == {row["id"] for row in rows}
    discovery = next(body for body in source.payloads if "collection_bounds" in body["aggs"])
    agg = discovery["aggs"]["collection_bounds"]
    assert agg["filter"] == discovery["post_filter"]
    assert agg["aggs"]["lower"]["min"]["field"] == f"{axis}_data"
    assert "01011990" not in json.dumps(source.payloads)
    assert any(body["query"]["function_score"]["query"]["bool"].get("must_not") for body in source.payloads)


@responses.activate
def test_open_lower_bound_is_not_filled(stf):
    source = Source(make_rows(1)).install()
    stf.listar_decisoes(data_julgamento_inicio="1980-01-01")
    ranges = source.payloads[0]["query"]["function_score"]["query"]["bool"]["filter"]
    assert ranges[1] == {"range": {"julgamento_data": {"format": "ddMMyyyy", "from": "01011980"}}}


@pytest.mark.parametrize("missing", [False, True])
@responses.activate
def test_saturated_day_and_missing_raise(stf, monkeypatch, missing):
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    rows = make_rows(3, days=1)
    if missing:
        for row in rows:
            row["julgamento_data"] = None
    Source(rows).install()
    with pytest.raises(ValueError, match=r"sem data|saturado"):
        stf.listar_decisoes()


@responses.activate
def test_explicit_page_keeps_offset_without_slicing(stf):
    source = Source(make_rows(10001)).install()
    df = stf.listar_decisoes(paginas=[2], tamanho_pagina=3)
    assert list(df.id) == ["doc-3", "doc-4", "doc-5"]
    assert data_payloads(source)[0]["from"] == 3
    assert not any("collection_bounds" in body["aggs"] for body in source.payloads)


@pytest.mark.parametrize("kind", ["missing", "empty", "wrong_base", "duplicated_page", "duplicated_pages"])
@responses.activate
def test_document_identity_is_required_and_unique(stf, kind):
    rows = make_rows(4)
    if kind == "missing":
        rows[0].pop("id")
    elif kind == "empty":
        rows[0]["id"] = ""
    elif kind == "wrong_base":
        rows[0]["base"] = "acordaos"
    elif kind == "duplicated_page":
        rows[1]["id"] = rows[0]["id"]
    else:
        rows[2]["id"] = rows[0]["id"]
    Source(rows).install()
    with pytest.raises(ValueError, match=r"identidade|duplicad"):
        stf.listar_decisoes(tamanho_pagina=2)


@pytest.mark.parametrize(
    "total",
    [{"value": 2, "relation": "gte"}, {"value": True, "relation": "eq"}, {"value": -1, "relation": "eq"}, 2, {}],
)
def test_inexact_total_rejected(total):
    response = json.loads(load_sample("stf", "collection/limites.json"))
    response["result"]["hits"]["total"] = total
    with pytest.raises(ValueError):
        exact_total(response)


@pytest.mark.parametrize("when", ["page", "after"])
@responses.activate
def test_count_change_during_window_fails(stf, when):
    source = Source(make_rows(4)).install()

    def change(body):
        if (when == "page" and body["from"] == 2) or (when == "after" and len(source.payloads) == 4):
            source.rows.pop()

    source.before = change
    with pytest.raises(ValueError, match="Contagem STF mudou"):
        stf.listar_decisoes(tamanho_pagina=2)


@responses.activate
def test_equal_counts_with_mutation_do_not_claim_snapshot(stf, tmp_path):
    source = Source(make_rows(4)).install()

    def mutate(body):
        if body["from"] == 2:
            source.rows[0] = dict(source.rows[0], id="new-first")

    source.before = mutate
    df = stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    assert len(df) == 4
    assert set(df.id) != {row["id"] for row in source.rows}
    assert "snapshot" not in json.dumps(manifest(tmp_path)).lower()
    assert "sem garantir snapshot" in stf.listar_decisoes.__doc__


def test_checkpoint_schema_is_forbid_and_accepts_path(tmp_path):
    inp = InputListarDecisoesSTF(pesquisa="*", retomada=tmp_path)
    assert inp.retomada == tmp_path
    with pytest.raises(ValidationError):
        InputListarDecisoesSTF.model_validate({"pesquisa": "*", "checkpoint": tmp_path})


def test_bounds_payload_applies_post_filter_and_exact_format():
    payload = bounds_payload(build_payload(filtros(classe="Rcl"), tamanho_pagina=0), "julgamento_data")
    agg = payload["aggs"]["collection_bounds"]
    assert agg["filter"] == payload["post_filter"]
    assert agg["aggs"]["lower"] == {"min": {"field": "julgamento_data", "format": "yyyy-MM-dd"}}


class ReplicaSource(Source):
    """Réplicas que discordam do score: a ordem por relevância muda a cada requisição."""

    def __init__(self, rows):
        super().__init__(rows)
        self.score_requests = 0

    def select(self, body):
        rows = super().select(body)
        if body["sort"] == [{"id": "asc"}]:
            return sorted(rows, key=lambda row: row["id"])
        self.score_requests += 1
        return rows if self.score_requests % 2 else rows[::-1]


@responses.activate
def test_full_collection_orders_by_id_despite_unstable_scores(stf):
    source = ReplicaSource(make_rows(7)).install()
    df = stf.listar_decisoes(tamanho_pagina=2)
    assert sorted(df.id) == sorted(f"doc-{i}" for i in range(7))
    assert all(body["sort"] == [{"id": "asc"}] for body in data_payloads(source))


@responses.activate
def test_explicit_pages_keep_portal_order(stf):
    source = Source(make_rows(5)).install()
    stf.listar_decisoes(paginas=[1], tamanho_pagina=2)
    assert data_payloads(source)[0]["sort"] == [{"_score": "desc"}, {"id": "asc"}]


@responses.activate
def test_checkpoint_dir_e_resume_deprecados_seguem_como_retomada(stf, tmp_path):
    """``checkpoint_dir`` é o nome antigo de ``retomada``; ``resume`` é ignorado, e a pasta da mesma busca retoma."""
    Source(make_rows(2)).install()
    with pytest.warns(DeprecationWarning, match="'checkpoint_dir' está deprecado. Use 'retomada'"):
        esperado = stf.listar_decisoes(checkpoint_dir=tmp_path)
    with pytest.warns(DeprecationWarning, match="'resume' está deprecado e é ignorado"):
        df = stf.listar_decisoes(retomada=tmp_path, resume=False)  # antes, False na pasta ocupada levantava
    assert set(df.id) == set(esperado.id)
    with pytest.raises(ValueError, match="'retomada' e 'checkpoint_dir' ao mesmo tempo"):
        stf.listar_decisoes(retomada=tmp_path, checkpoint_dir=tmp_path)
