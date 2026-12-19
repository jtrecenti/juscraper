"""Integration tests for the TJSC scraper.

Os filtros conferidos na auditoria de 17/12/2026 (#1127) vão pelo ``cjsg_download``, que dá o total ("N
documentos encontrados" da página crua, lido por ``_contagem``, o mesmo que a paginação usa) e a página 1 no
mesmo pedido, contra o da página 1 crua de ``TERMO`` (fixture ``brutos``): 815.783 em 18/12/2026.
"""
import pytest

from juscraper.courts.tjsc.client import TJSCScraper
from juscraper.courts.tjsc.download import _contagem
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1


@pytest.mark.integration
class TestCJSGTJSC(CJSGComum):
    """Tests for cjsg of TJSC."""

    raspador = TJSCScraper
    colunas_minimas = ("processo", "ementa", "relator")

    def test_filtro_buscar_em(self, scraper: TJSCScraper, brutos: list) -> None:
        """No inteiro teor o termo acha mais documentos: 3.958.638 em 18/12/2026.

        A página não diz onde o termo foi achado, e a conferência é só pelo total, que sobe.
        """
        com = scraper.cjsg_download(TERMO, paginas=1, buscar_em="inteiro_teor")
        assert total_da_pagina_1(_contagem, com) > total_da_pagina_1(_contagem, brutos)

    def test_filtro_processo(self, scraper: TJSCScraper, brutos: list) -> None:
        """O número com máscara traz só o processo: 1 documento em 18/12/2026."""
        com = scraper.cjsg_download(TERMO, paginas=1, processo="5020554-95.2023.8.24.0008")
        assert 0 < total_da_pagina_1(_contagem, com) < total_da_pagina_1(_contagem, brutos)
        assert set(scraper.cjsg_parse(com)["processo"]) == {"5020554-95.2023.8.24.0008"}

    def test_cjsg_publico(self, scraper: TJSCScraper) -> None:
        """Exercita o ``cjsg`` público ao vivo (os filtros acima vão por ``cjsg_download``)."""
        df = scraper.cjsg(TERMO, paginas=1, processo="5020554-95.2023.8.24.0008")
        assert set(df["processo"]) == {"5020554-95.2023.8.24.0008"}
