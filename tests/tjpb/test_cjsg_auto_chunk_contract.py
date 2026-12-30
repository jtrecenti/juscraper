"""Contrato offline do ``auto_chunk`` do TJPB: a busca acima do teto é dividida pela data que o backend filtra.

O portal de mentira responde com os acórdãos reais dos samples
``results_normal_page_0{1,2}.json`` e ``filtro_data.json`` (sem repetir
``_id``), filtrados pelas datas do payload e paginados por ``page``. Ele
filtra as datas por ``dt_ementa``, como o backend na busca com termo.
As datas vão em ``DD/MM/AAAA``, o único formato que a API aceita (medido em 29/11/2026: em
ISO, ela responde HTTP 500), e o portal de mentira recusa as outras. Só o
total e o teto (10 no lugar de 10.000) são do teste.
"""
from datetime import date

import pytest
import responses

import juscraper as jus
from juscraper.common.exceptions import BuscaIncompletaWarning
from tests.tjpb._cjsg_auto_chunk_contract import _data, _hits, _portal

# O aviso da primeira divisão tem teste próprio; nos demais é esperado.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


portal = pytest.fixture(_portal, name="portal")


def test_busca_acima_do_teto_e_dividida_por_data_e_vem_inteira(portal):
    total = len(_hits())
    aviso = f"TJPB: a busca tem {total} resultados.*dividida por data_julgamento"
    with pytest.warns(UserWarning, match=aviso) as avisos:
        df = jus.scraper("tjpb").cjsg("dano moral")

    assert len(df) == total
    assert sum(aviso.category is not BuscaIncompletaWarning for aviso in avisos) == 1
    # A busca original vai sem data; a divisão vai do piso até hoje, em DD/MM/AAAA.
    assert portal.pedidos[0]["jurisprudencia"]["dt_inicio"] == ""
    assert portal.pedidos[1]["jurisprudencia"]["dt_fim"] == "29/11/2026"
    inicios = [_data(pedido["jurisprudencia"]["dt_inicio"]) for pedido in portal.pedidos[1:]]
    assert min(inicios) == date(1990, 1, 1)
    assert all(pedido["jurisprudencia"]["ementa"] == "dano moral" for pedido in portal.pedidos)
    # O token CSRF é pedido uma vez, não por janela.
    assert sum(chamada.request.method == "GET" for chamada in responses.calls) == 1
