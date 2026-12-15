"""Respostas offline do contrato de coleta, com transporte HTTP interceptado."""

import copy
import json
from datetime import date, datetime, timezone

import responses

from juscraper.courts.stf.download import BASE_URL, build_payload
from juscraper.courts.stf.schemas import InputContarDecisoesSTF
from tests._helpers import load_sample


def filtros(pesquisa=None, **kwargs):
    """Os filtros de ``build_payload`` como o client os entrega, com as datas já em ``ddMMyyyy``.

    ``model_construct`` não valida: ``pesquisa=None`` é a busca por tudo, e os
    demais campos ficam com o default do schema.
    """
    return InputContarDecisoesSTF.model_construct(pesquisa=pesquisa, **kwargs)


def payload_esperado(pesquisa=None, *, pagina=1, tamanho_pagina=10, reference_time=None, **kwargs):
    """O corpo de ``build_payload`` para a busca com estes filtros e esta página."""
    return build_payload(
        filtros(pesquisa, **kwargs), pagina=pagina, tamanho_pagina=tamanho_pagina, reference_time=reference_time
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


def sample_rows():
    return json.loads(load_sample("stf", "listar_decisoes/single_page.json"))["result"]["hits"]["hits"]


def make_rows(count, start="1988-01-01", days=2):
    from datetime import timedelta

    source = sample_rows()[0]["_source"]
    return [
        dict(
            source,
            id=f"doc-{i}",
            julgamento_data=(date.fromisoformat(start) + timedelta(days=i % days)).isoformat(),
            publicacao_data=(date.fromisoformat(start) + timedelta(days=i % days)).isoformat(),
        )
        for i in range(count)
    ]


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
        response = json.loads(load_sample("stf", "collection/limites.json"))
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
        else:
            result.pop("aggregations")
        return 200, {}, json.dumps(response)

    def select(self, body):
        rows = self.rows
        query = body["query"]["function_score"]["query"]["bool"]
        for clause in query["filter"]:
            if "range" in clause:
                field, interval = next(iter(clause["range"].items()))
                lower = datetime.strptime(interval["from"], "%d%m%Y").date().isoformat() if "from" in interval else None
                upper = datetime.strptime(interval["lte"], "%d%m%Y").date().isoformat() if "lte" in interval else None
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


def manifest(directory):
    """O ``manifest.json`` da pasta de retomada."""
    return json.loads((directory / "manifest.json").read_text(encoding="utf-8"))


def write_manifest(directory, value):
    """Regrava o ``manifest.json`` da pasta de retomada."""
    (directory / "manifest.json").write_text(json.dumps(value), encoding="utf-8")


def add_sample(sample, integral=False, **kwargs):
    """Registra a resposta para o payload esperado; ``integral`` é a coleta com ``paginas=None``."""
    response = json.loads(load_sample("stf", f"listar_decisoes/{sample}"))
    if kwargs.get("classe"):
        value = kwargs["classe"]
        kwargs["classe"] = sorted(set([value] if isinstance(value, str) else value))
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


def coletar_no_formato_antigo(stf, pesquisa=None, **kwargs):
    """Coleta pela pasta antiga do STF (``version`` 1), como a 0.6.0 gravava, sem passar pelo ``listar_decisoes``.

    A coleta nova grava no formato comum; os contratos da pasta antiga, lida e
    retomada até a 0.8.0, precisam dela gravada como antes.
    """
    from juscraper.courts.stf._collection import Collection
    from juscraper.courts.stf._input import search_input
    from juscraper.courts.stf.schemas import InputListarDecisoesSTF
    from juscraper.utils.params import normalize_paginas

    kwargs["paginas"] = normalize_paginas(kwargs.get("paginas"))
    inp, limites = search_input(
        InputListarDecisoesSTF, "STFScraper.listar_decisoes()", "*" if pesquisa is None else pesquisa, kwargs
    )
    return Collection(stf._buscar, stf.sleep_time, inp, limites).run()  # noqa: SLF001 - a busca do raspador, como o client a passa
