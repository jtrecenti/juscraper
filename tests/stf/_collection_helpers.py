"""Respostas offline do contrato de coleta, com transporte HTTP interceptado."""

import contextlib
import copy
import functools
import json
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import responses

from juscraper.courts.stf.download import BASE_URL, build_payload
from juscraper.courts.stf.parse import TIPOS
from juscraper.courts.stf.schemas import InputListarFacetasSTF
from juscraper.utils.pagination.pasta import BANCO
from tests._helpers import load_sample


def filtros(pesquisa=None, **kwargs):
    """Os filtros de ``build_payload`` como o client os entrega, com as datas já em ``ddMMyyyy``.

    ``model_construct`` não valida: ``pesquisa=None`` é a busca por tudo, e os
    demais campos ficam com o default do schema. A ``classe`` solta vira lista, como no schema.
    """
    if isinstance(classe := kwargs.get("classe"), str):
        kwargs["classe"] = [classe]
    return InputListarFacetasSTF.model_construct(pesquisa=pesquisa, **kwargs)


def payload_esperado(
    pesquisa=None, *, pagina=1, tamanho_pagina=10, reference_time=None, incluir_inteiro_teor=False, **kwargs
):
    """O corpo de ``build_payload`` para a busca com estes filtros e esta página."""
    return build_payload(
        filtros(pesquisa, **kwargs),
        pagina=pagina,
        tamanho_pagina=tamanho_pagina,
        reference_time=reference_time,
        incluir_inteiro_teor=incluir_inteiro_teor,
    )


def assert_filtros_no_corpo(corpo, pesquisa, classes):
    """Nomes de campo do Elasticsearch para os filtros que os contratos passam juntos (#514).

    Escritos à mão, e não derivados de ``build_payload``: base ``acordaos``,
    ``classes``, inteiro teor e as datas de julgamento (01/01/2024 a 31/12/2024)
    e de publicação (01/02/2024 a 30/11/2024).
    """
    assert corpo["post_filter"]["bool"]["must"] == [
        {"term": {"base": "acordaos"}},
        {"terms": {"processo_classe_processual_unificada_classe_sigla.keyword": classes}},
    ]
    consulta_bool = corpo["query"]["function_score"]["query"]["bool"]
    busca = consulta_bool["filter"][0]["query_string"]
    assert busca["query"] == pesquisa
    assert "inteiro_teor_texto.plural" in busca["fields"]
    assert consulta_bool["filter"][1:] == [
        {"range": {"julgamento_data": {"format": "ddMMyyyy", "from": "01012024", "lte": "31122024"}}},
        {"range": {"publicacao_data": {"format": "ddMMyyyy", "from": "01022024", "lte": "30112024"}}},
    ]


#: Os filtros que :func:`assert_filtros_no_corpo` confere, como quem chama o raspador os passa.
TODOS_OS_FILTROS = {
    "base": "acordaos",
    "classe": ["Rcl", "ARE"],
    "buscar_em": "inteiro_teor",
    "data_julgamento_inicio": "01/01/2024",
    "data_julgamento_fim": "31/12/2024",
    "data_publicacao_inicio": "01/02/2024",
    "data_publicacao_fim": "30/11/2024",
}
#: As datas de ``TODOS_OS_FILTROS`` como chegam a ``build_payload``, em ``ddMMyyyy``.
DATAS_NO_PAYLOAD = {
    "data_julgamento_inicio": "01012024",
    "data_julgamento_fim": "31122024",
    "data_publicacao_inicio": "01022024",
    "data_publicacao_fim": "30112024",
}


@functools.cache
def _sample_row_source():
    return json.loads(load_sample("stf", "listar_decisoes/single_page.json"))["result"]["hits"]["hits"][0]["_source"]


@functools.cache
def _sample_row_compacto():
    """Mesmas chaves de ``_sample_row_source`` com textos curtos, para os lotes de 10.000 linhas."""
    base = _sample_row_source()
    return {
        chave: (valor[:32] if isinstance(valor, str) and len(valor) > 40 and not valor.startswith("http") else valor)
        for chave, valor in base.items()
    }


@functools.cache
def _limites_template():
    return json.loads(load_sample("stf", "collection/limites.json"))


def make_rows(count, start="1988-01-01", days=2, *, base="acordaos", compacto=False):
    """``count`` linhas do sample, de ``id`` próprio; ``compacto`` encurta os textos (lotes de 10.000 linhas).

    O sample é de monocráticas: nos acórdãos, só a ``base`` e o campo do texto mudam.
    """
    source = _sample_row_compacto() if compacto else _sample_row_source()
    datas = [(date.fromisoformat(start) + timedelta(days=i)).isoformat() for i in range(days)]
    return [
        dict(
            source,
            **({"inteiro_teor_texto": None} if base == "acordaos" else {}),
            base=base,
            id=f"doc-{i}",
            julgamento_data=datas[i % days],
            publicacao_data=datas[i % days],
        )
        for i in range(count)
    ]


def _data_iso(ddmmyyyy):
    """A data ``ddMMyyyy`` do payload em ISO; o fuso não muda a data, só evita o ``datetime`` ingênuo."""
    return datetime.strptime(ddmmyyyy, "%d%m%Y").replace(tzinfo=timezone.utc).date().isoformat()


class Source:
    def __init__(self, rows):
        self.rows = rows
        self.payloads = []
        self.before = None

    def install(self):
        responses.add_callback(responses.POST, BASE_URL, callback=self.respond, content_type="application/json")
        return self

    def respond(self, request):
        body = json.loads(request.body)
        self.payloads.append(body)
        if self.before:
            self.before(body)
        rows = self.select(body)
        response = copy.deepcopy(_limites_template())
        result = response["result"]
        result["hits"]["total"]["value"] = len(rows)
        start = body["from"]
        end = start + body["size"]
        result["hits"]["hits"] = [{"_source": row} for row in rows[start:end]]
        if "collection_bounds" in body["aggs"]:
            field = body["aggs"]["collection_bounds"]["aggs"]["lower"]["min"]["field"]
            dates = sorted(row[field] for row in rows if row.get(field))
            agg = result["aggregations"]["collection_bounds"]
            agg["doc_count"] = len(rows)
            agg["missing"]["doc_count"] = len(rows) - len(dates)
            for name, value in (("lower", dates[0] if dates else None), ("upper", dates[-1] if dates else None)):
                if value is None:
                    agg[name] = {"value": None}
                else:
                    agg[name] = {
                        "value": datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp() * 1000,
                        "value_as_string": value,
                    }
        elif "base_agg" in body["aggs"]:
            por_base = Counter(row["base"] for row in rows)
            result["aggregations"] = {"base_agg": {"buckets": {tipo: {"doc_count": por_base[tipo]} for tipo in TIPOS}}}
        else:
            result.pop("aggregations")
        return 200, {}, json.dumps(response)

    def select(self, body):
        rows = self.rows
        query = body["query"]["function_score"]["query"]["bool"]
        for clause in query["filter"]:
            if "range" in clause:
                field, interval = next(iter(clause["range"].items()))
                lower = _data_iso(interval["from"]) if "from" in interval else None
                upper = _data_iso(interval["lte"]) if "lte" in interval else None
                rows = [
                    row
                    for row in rows
                    if row.get(field)
                    and (lower is None or row[field] >= lower)
                    and (upper is None or row[field] <= upper)
                ]
        for clause in query.get("must_not", []):
            rows = [row for row in rows if not row.get(clause["exists"]["field"])]
        return rows


def data_payloads(source):
    """Os pedidos de páginas (``size`` > 0), sem os de contagem."""
    return [body for body in source.payloads if body["size"]]


def ler_meta(directory):
    """Os metadados da tabela ``meta`` do ``retomada.sqlite``."""
    with contextlib.closing(sqlite3.connect(directory / BANCO)) as con:
        return {chave: json.loads(valor) for chave, valor in con.execute("SELECT chave, valor FROM meta")}


def add_sample(sample, *, integral=False, **kwargs):
    """Registra a resposta para o payload esperado; ``integral`` é a coleta com ``paginas=None``.

    Nos acórdãos, a listagem pede o texto inteiro por padrão.
    """
    kwargs.setdefault("incluir_inteiro_teor", kwargs.get("base", "acordaos") == "acordaos")
    response = json.loads(load_sample("stf", f"listar_decisoes/{sample}"))
    if kwargs.get("classe"):
        value = kwargs["classe"]
        kwargs["classe"] = sorted([value] if isinstance(value, str) else value)
    expected = payload_esperado(**kwargs)
    expected["aggs"] = {}
    expected["track_total_hits"] = True
    if integral:
        expected["sort"] = [{"id": "asc"}]

    def match(request):
        actual = json.loads(request.body)
        wanted = copy.deepcopy(expected)
        wanted["query"]["function_score"]["functions"] = actual["query"]["function_score"]["functions"]
        return (actual == wanted, "payload de coleta diferente do esperado")

    def count_match(request):
        actual = json.loads(request.body)
        wanted = copy.deepcopy(expected)
        wanted["query"]["function_score"]["functions"] = actual["query"]["function_score"]["functions"]
        wanted["from"] = wanted["size"] = 0
        return (actual == wanted, "payload de contagem diferente do esperado")

    responses.add(responses.POST, BASE_URL, json=response, match=[match])
    if kwargs.get("pagina", 1) == 1:
        responses.add(responses.POST, BASE_URL, json=response, match=[count_match])
