"""Contrato offline do ``auto_chunk`` do TJRO: a busca acima do teto é dividida por data de julgamento.

O portal de mentira responde com os 20 acórdãos reais dos samples
``results_normal_page_0{1,2}.json``, filtrados pelas datas do payload
(``dtjulgamento_inicio``/``dtjulgamento_fim``, limites inclusivos, como medido
ao vivo em 16/11/2026) e paginados por ``from``/``size``. Só o total e o teto
(10 no lugar de 10.000) são do teste.
"""

import pytest

import juscraper as jus
from juscraper.common.exceptions import BuscaIncompletaWarning
from tests.tjro._cjsg_auto_chunk_contract import HOJE, _portal

# O aviso da primeira divisão tem teste próprio; nos demais é esperado.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


portal = pytest.fixture(_portal, name="portal")


def test_busca_acima_do_teto_e_dividida_por_data_de_julgamento_e_vem_inteira(portal):
    with pytest.warns(UserWarning, match="TJRO: a busca tem 20 resultados.*dividida por data_julgamento") as avisos:
        df = jus.scraper("tjro").cjsg("dano moral")

    assert len(df) == 20
    assert not df.duplicated(subset=["processo", "data_julgamento", "ementa"]).any()
    assert sum(aviso.category is not BuscaIncompletaWarning for aviso in avisos) == 1
    # A busca original vai sem data; a divisão vai do piso até hoje, em ISO.
    assert "dtjulgamento_inicio" not in portal.pedidos[0]["fields"]
    assert portal.pedidos[1]["fields"]["dtjulgamento_fim"] == HOJE
    assert min(pedido["fields"]["dtjulgamento_inicio"] for pedido in portal.pedidos[1:]) == "1990-01-01"
    assert all(pedido["fields"]["query"] == "dano moral" for pedido in portal.pedidos)
