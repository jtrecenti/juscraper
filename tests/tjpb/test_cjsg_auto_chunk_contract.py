"""Contrato offline do ``auto_chunk`` do TJPB: a busca acima do teto é dividida pela data que o backend filtra.

O portal de mentira responde com os acórdãos reais dos samples
``results_normal_page_0{1,2}.json`` e ``filtro_data.json`` (sem repetir
``_id``), filtrados pelas datas do payload e paginados por ``page``. O backend
filtra ``dt_inicio``/``dt_fim`` por uma data interna de disponibilização, que
a resposta não traz; aqui ``dt_ementa`` faz o papel dela. As datas vão em
``DD/MM/AAAA``, o único formato que a API aceita (medido em 29/11/2026: em
ISO, ela responde HTTP 500), e o portal de mentira recusa as outras. Só o
total e o teto (10 no lugar de 10.000) são do teste.
"""
import functools
import json
from datetime import date, datetime

import pytest
import responses

import juscraper as jus
from juscraper.courts.tjpb import download
from tests._helpers import CasoAutoChunk, PortalComTeto, load_sample
from tests.tjpb._helpers import add_get_classes

TETO = 10
HOJE = "2026-11-29"

# O aviso da primeira divisão tem teste próprio; nos demais é esperado.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


@functools.cache
def _hits() -> list[dict]:
    amostras = ("results_normal_page_01", "results_normal_page_02", "filtro_data")
    por_id = {
        hit["_id"]: hit for nome in amostras for hit in json.loads(load_sample("tjpb", f"cjsg/{nome}.json"))["hits"]
    }
    return list(por_id.values())


def _data(texto: str) -> date:
    return datetime.strptime(texto, "%d/%m/%Y").date()  # noqa: DTZ007 - data sem hora


def _portal(mocker):
    """Registra o portal de mentira e entrega o estado com os payloads recebidos.

    ``portal.falhar`` recebe um predicado do filtro: o pedido que o satisfaz cai sem resposta.
    """
    estado = PortalComTeto(mocker, download, TETO, HOJE)

    def responder(request):
        payload = json.loads(request.body)
        filtro = payload["jurisprudencia"]
        estado.receber(payload, filtro)
        if payload["page"] * download.RESULTS_PER_PAGE > TETO:
            return (500, {}, "Whoops, looks like something went wrong.")
        # ``_data`` levanta com a data em ISO, como a API, que responde HTTP 500.
        inicio = _data(filtro["dt_inicio"]) if filtro["dt_inicio"] else date.min
        fim = _data(filtro["dt_fim"]) if filtro["dt_fim"] else date.max
        hits = [hit for hit in _hits() if inicio <= _data(hit["dt_ementa"]) <= fim]
        comeco = (payload["page"] - 1) * download.RESULTS_PER_PAGE
        corpo = {"total": len(hits), "hits": hits[comeco:comeco + download.RESULTS_PER_PAGE]}
        return (200, {"Content-Type": "application/json"}, json.dumps(corpo))

    with responses.mock:
        add_get_classes()
        responses.add_callback(responses.POST, download.SEARCH_URL, callback=responder)
        yield estado


portal = pytest.fixture(_portal, name="portal")
AUTO_CHUNK = CasoAutoChunk(
    "tjpb", _portal, "data_julgamento",
    datas=lambda payload: (_data(payload["jurisprudencia"]["dt_inicio"]), _data(payload["jurisprudencia"]["dt_fim"])),
    janela=({"data_julgamento_inicio": "2024-01-01", "data_julgamento_fim": "31/12/2025"}, 14),
    teto=({}, "o portal só entrega a primeira página;", 10, 1),
    falha=(
        lambda filtro: filtro["dt_inicio"] == "01/01/2022" and filtro["dt_fim"] != "31/12/2025",
        {"data_julgamento_inicio": "01/01/2022", "data_julgamento_fim": "31/12/2025"},
        18,
    ),
)


def test_busca_acima_do_teto_e_dividida_por_data_e_vem_inteira(portal):
    total = len(_hits())
    aviso = f"TJPB: a busca tem {total} resultados.*dividida por data_julgamento"
    with pytest.warns(UserWarning, match=aviso) as avisos:
        df = jus.scraper("tjpb").cjsg("dano moral")

    assert len(df) == total
    assert len(avisos) == 1
    # A busca original vai sem data; a divisão vai do piso até hoje, em DD/MM/AAAA.
    assert portal.pedidos[0]["jurisprudencia"]["dt_inicio"] == ""
    assert portal.pedidos[1]["jurisprudencia"]["dt_fim"] == "29/11/2026"
    inicios = [_data(pedido["jurisprudencia"]["dt_inicio"]) for pedido in portal.pedidos[1:]]
    assert min(inicios) == date(1990, 1, 1)
    assert all(pedido["jurisprudencia"]["ementa"] == "dano moral" for pedido in portal.pedidos)
    # O token CSRF é pedido uma vez, não por janela.
    assert sum(chamada.request.method == "GET" for chamada in responses.calls) == 1
