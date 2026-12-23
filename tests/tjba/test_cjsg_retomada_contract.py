"""Contrato da ``retomada=`` no cjsg do TJBA: a busca dividida por data de publicação, interrompida e retomada.

O portal de mentira é o de ``test_cjsg_auto_chunk_contract.py`` (20 decisões
reais: 19 publicadas em 29/12/2025 e 1 em 30/12/2025, teto de 15), mais uma
decisão publicada em 30/12/2025 que o portal devolve também no topo da janela
do dia 29: a retirada dos repetidos entre janelas tem de dar o mesmo resultado
com e sem retomada.
"""
import json
import warnings

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjba import download
from tests._helpers import PortalComTeto
from tests.tjba._cjsg_auto_chunk_contract import HOJE, POR_PAGINA, TETO, _decisoes

pytestmark = [
    # Os avisos da divisão e do dia acima do teto têm teste próprio em tests/tjba/test_cjsg_auto_chunk_contract.py.
    pytest.mark.filterwarnings(
        "ignore:.*Ela será dividida por:UserWarning", "ignore:.*os 15 primeiros:UserWarning"
    ),
]
_REPETIDA = {**_decisoes()[1], "hash": "repetida", "dataPublicacao": "2025-12-30T03:00:00Z"}


def _da_janela(inicio: str, fim: str) -> list[dict]:
    """As decisões da janela; a do dia 29 traz a repetida, do dia 30, no topo."""
    decisoes = [d for d in [_REPETIDA, *_decisoes()] if inicio <= d["dataPublicacao"][:10] <= fim]
    if inicio <= "2025-12-29" <= fim and _REPETIDA not in decisoes:
        decisoes.insert(0, _REPETIDA)
    return decisoes


@pytest.fixture
def portal(mocker):
    estado = PortalComTeto(mocker, download, TETO, HOJE)

    def responder(request):
        variaveis = json.loads(request.body)["variables"]
        estado.receber(variaveis, variaveis)
        filtro = variaveis["decisaoFilter"]
        decisoes = _da_janela(filtro["dataInicial"][:10], filtro.get("dataFinal", "9999")[:10])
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


def _pedido(variaveis: dict) -> tuple[str, str, int]:
    filtro = variaveis["decisaoFilter"]
    return filtro["dataInicial"][:10], filtro.get("dataFinal", "")[:10], variaveis["pageNumber"]


def test_divisao_interrompida_e_retomada_sem_repetir_janela_nem_pagina(portal, tmp_path):
    tjba = jus.scraper("tjba")
    sem_retomada = tjba.cjsg("dano moral", tamanho_pagina=POR_PAGINA)
    assert (sem_retomada["hash"] == "repetida").sum() == 1
    portal.pedidos.clear()

    # A janela do dia 29 cai na segunda página, depois de gravar a primeira.
    portal.falhar = lambda variaveis: _pedido(variaveis) == ("2025-12-29", "2025-12-29", 1)
    with pytest.raises(ColetaParcialError, match="mesma retomada=") as erro:
        tjba.cjsg("dano moral", tamanho_pagina=POR_PAGINA, retomada=tmp_path)
    assert (erro.value.resultado["hash"] == "repetida").sum() == 1
    primeira_sessao = [_pedido(pedido) for pedido in portal.pedidos]
    portal.pedidos.clear()

    portal.falhar = None
    df = tjba.cjsg("dano moral", tamanho_pagina=POR_PAGINA, retomada=tmp_path)

    retomados = [_pedido(pedido) for pedido in portal.pedidos]
    # Conta de novo o dia 29, incompleto (a página 0), recomeça na página que faltava e segue pelas janelas mais
    # antigas, ainda não visitadas; nenhuma janela partida ou completa é pedida de novo, e nenhuma outra página
    # gravada volta.
    contagem = ("2025-12-29", "2025-12-29", 0)
    assert retomados[:3] == [contagem, ("2025-12-29", "2025-12-29", 1), ("2025-12-29", "2025-12-29", 2)]
    assert all(fim < "2025-12-29" for _, fim, _ in retomados[3:])
    assert set(retomados) & set(primeira_sessao) == {contagem}
    pd.testing.assert_frame_equal(df, sem_retomada)


def test_divisao_completa_nao_requisita_e_nao_repete_o_aviso(portal, tmp_path):
    tjba = jus.scraper("tjba")
    primeira = tjba.cjsg("dano moral", tamanho_pagina=POR_PAGINA, retomada=tmp_path)
    portal.pedidos.clear()

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        segunda = tjba.cjsg("dano moral", tamanho_pagina=POR_PAGINA, retomada=tmp_path)

    assert not portal.pedidos
    assert not any("Ela será dividida" in str(aviso.message) for aviso in avisos)
    pd.testing.assert_frame_equal(primeira, segunda)


@pytest.mark.usefixtures("portal")
def test_parametro_diferente_na_mesma_pasta_levanta(tmp_path):
    tjba = jus.scraper("tjba")
    tjba.cjsg("dano moral", tamanho_pagina=POR_PAGINA, retomada=tmp_path)

    with pytest.raises(ValueError, match="tamanho_pagina"):
        tjba.cjsg("dano moral", tamanho_pagina=TETO, retomada=tmp_path)
