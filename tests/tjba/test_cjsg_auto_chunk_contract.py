"""Contrato offline do ``auto_chunk`` do TJBA: a busca acima do teto é dividida por data de publicação.

O portal de mentira responde com as 20 decisões reais dos samples
``results_normal_page_0{1,2}.json`` (19 publicadas em 29/12/2025 e 1 em
30/12/2025), filtradas por ``dataInicial``/``dataFinal`` (limites inclusivos,
como medido ao vivo em 16/11/2026) e paginadas. Só as contagens e o teto (15
no lugar de 10.000) são do teste. O dia 29 sozinho passa desse teto.
"""
import json
from datetime import date

import pytest
import responses

import juscraper as jus
from juscraper.courts.tjba import download
from tests._helpers import CasoAutoChunk, PortalComTeto, load_sample

TETO = 15
POR_PAGINA = 5

# O aviso da primeira divisão tem teste próprio; nos demais é esperado.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


def _decisoes() -> list[dict]:
    paginas = [json.loads(load_sample("tjba", f"cjsg/results_normal_page_0{n}.json")) for n in (1, 2)]
    decisoes = [decisao for pagina in paginas for decisao in pagina["data"]["filter"]["decisoes"]]
    return sorted(decisoes, key=lambda decisao: decisao["dataPublicacao"], reverse=True)


HOJE = "2026-11-16"


def _portal(mocker):
    """Registra o portal de mentira e entrega o estado com as variáveis GraphQL recebidas.

    ``portal.falhar`` recebe um predicado do ``decisaoFilter``: o pedido que o satisfaz cai sem resposta.
    """
    estado = PortalComTeto(mocker, download, TETO, HOJE)

    def responder(request):
        variaveis = json.loads(request.body)["variables"]
        estado.receber(variaveis, variaveis["decisaoFilter"])
        if (variaveis["pageNumber"] + 1) * variaveis["itemsPerPage"] > TETO:
            return (200, {}, json.dumps({"data": None, "errors": [{"message": "Internal Server Error(s)"}]}))
        filtro = variaveis["decisaoFilter"]
        inicio, fim = filtro["dataInicial"][:10], filtro.get("dataFinal", "9999")[:10]
        decisoes = [d for d in _decisoes() if inicio <= d["dataPublicacao"][:10] <= fim]
        corte = variaveis["pageNumber"] * variaveis["itemsPerPage"]
        corpo = {"data": {"filter": {
            "decisoes": decisoes[corte:corte + variaveis["itemsPerPage"]],
            "pageCount": -(-len(decisoes) // variaveis["itemsPerPage"]),
            "itemCount": len(decisoes),
        }}}
        return (200, {"Content-Type": "application/json"}, json.dumps(corpo))

    with responses.RequestsMock() as rsps:
        rsps.add_callback(responses.POST, download.GRAPHQL_URL, callback=responder)
        yield estado


portal = pytest.fixture(_portal, name="portal")
AUTO_CHUNK = CasoAutoChunk(
    "tjba", _portal, "data_publicacao",
    datas=lambda variaveis: (
        date.fromisoformat(variaveis["decisaoFilter"]["dataInicial"][:10]),
        date.fromisoformat(variaveis["decisaoFilter"]["dataFinal"][:10]),
    ),
    janela=None,
    teto=({"tamanho_pagina": POR_PAGINA}, "o portal só entrega as 3 primeiras", 15, 3),
    # O dia 29 sozinho passa do teto e cai; o 30 fica.
    falha=(
        lambda filtro: filtro["dataInicial"][:10] == filtro.get("dataFinal", "")[:10] == "2025-12-29",
        {"tamanho_pagina": POR_PAGINA},
        16,
    ),
)


def test_busca_acima_do_teto_e_dividida_por_data_de_publicacao(portal):
    with pytest.warns(UserWarning, match=r"em 1 dia, .*passam dos 15 primeiros.*: 2025-12-29 \(19\)") as avisos:
        df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=POR_PAGINA)

    assert len(avisos) == 2  # o da primeira divisão e o do dia acima do teto
    # O dia 30 inteiro (1 decisão) e as 15 primeiras do dia 29, da janela mais recente para a mais antiga.
    assert len(df) == 16
    assert df["data_publicacao"].is_monotonic_decreasing
    # A busca original vai como sempre foi; a divisão manda as duas datas no formato do portal.
    assert "dataFinal" not in portal.pedidos[0]["decisaoFilter"]
    assert portal.pedidos[1]["decisaoFilter"]["dataFinal"] == f"{HOJE}T03:00:00.000Z"
    assert min(pedido["decisaoFilter"]["dataInicial"] for pedido in portal.pedidos) == "1980-02-01T03:00:00.000Z"
    assert all(pedido["decisaoFilter"]["assunto"] == "dano moral" for pedido in portal.pedidos)


@pytest.mark.usefixtures("portal")
def test_decisao_que_o_portal_repete_na_mesma_janela_fica_como_veio():
    """O sample traz a mesma decisão (``hash`` igual) duas vezes, com órgãos julgadores diferentes."""
    repetidos = [d["hash"] for d in _decisoes()]
    assert len(set(repetidos)) == 19

    with pytest.warns(UserWarning, match="os 15 primeiros"):
        brutos = jus.scraper("tjba").cjsg_download("dano moral", tamanho_pagina=POR_PAGINA)
    assert isinstance(brutos, list)  # sem retomada, as páginas

    baixados = [d["hash"] for pagina in brutos for d in pagina["data"]["filter"]["decisoes"]]
    assert baixados == [d["hash"] for d in _decisoes() if d["dataPublicacao"] > "2025-12-30"] + [
        d["hash"] for d in _decisoes() if d["dataPublicacao"] < "2025-12-30"
    ][:TETO]


@pytest.mark.usefixtures("portal")
def test_mesmo_hash_em_datas_diferentes_sao_duas_linhas(mocker):
    """Visto ao vivo em 16/11/2026: o ``hash`` é do texto, e o portal lista a decisão em duas datas."""
    decisoes = _decisoes()
    republicada = {**decisoes[1], "dataPublicacao": "2025-12-30T03:00:00Z"}
    mocker.patch(f"{__name__}._decisoes", return_value=[republicada, *decisoes])

    with pytest.warns(UserWarning, match="os 15 primeiros"):
        df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=POR_PAGINA)

    assert len(df) == 17
    assert (df["hash"] == republicada["hash"]).sum() == 2
    assert len(df[df["data_publicacao"] == date(2025, 12, 30)]) == 2
