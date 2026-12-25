"""``cpopg`` do TJSP contra o eSAJ ao vivo."""
import pandas as pd
import pytest

from juscraper.courts.tjsp.client import TJSPScraper

pytestmark = pytest.mark.integration

CNJ = "1000149-71.2024.8.26.0346"
CNJ_CUMPRIMENTO = "0000586-95.2025.8.26.0346"


def test_cpopg_um_processo(tjsp: TJSPScraper):
    """O processo sai em ``basicos``, e cada tabela é um DataFrame."""
    results = tjsp.cpopg(CNJ)

    assert {"basicos", "partes", "movimentacoes", "peticoes_diversas"} <= set(results)
    assert all(isinstance(tabela, pd.DataFrame) for tabela in results.values())
    assert results["basicos"]["processo"].tolist() == [CNJ]


def test_vinculos_do_principal_e_do_cumprimento(tjsp: TJSPScraper):
    """O principal lista o cumprimento de sentença com CNJ próprio, e o cumprimento aponta o principal."""
    vinculos = tjsp.vinculos([CNJ, CNJ_CUMPRIMENTO])

    ligados = vinculos[["id_cnj", "sentido", "processo_vinculado"]].values.tolist()
    assert [CNJ, "derivado", CNJ_CUMPRIMENTO] in ligados
    assert [CNJ_CUMPRIMENTO, "principal", CNJ] in ligados
