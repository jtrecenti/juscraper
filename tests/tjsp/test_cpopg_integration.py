"""``cpopg`` do TJSP contra o eSAJ ao vivo."""
import pandas as pd
import pytest

from juscraper.courts.tjsp.client import TJSPScraper

pytestmark = pytest.mark.integration

CNJ = "1000149-71.2024.8.26.0346"


@pytest.mark.parametrize("id_cnj", [CNJ, [CNJ]], ids=["texto", "lista"])
def test_cpopg_um_processo(tjsp: TJSPScraper, id_cnj):
    """O processo sai em ``basicos``, e cada tabela é um DataFrame."""
    results = tjsp.cpopg(id_cnj, method="html")

    assert {"basicos", "partes", "movimentacoes", "peticoes_diversas"} <= set(results)
    assert all(isinstance(tabela, pd.DataFrame) for tabela in results.values())
    assert results["basicos"]["id_processo"].tolist() == [CNJ]
