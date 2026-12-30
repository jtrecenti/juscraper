"""Integration tests for the TJSC scraper.

Os filtros conferidos na auditoria de 17/12/2026 (#1127) vão pelo ``cjsg_download``, que dá o total ("N
documentos encontrados" da página crua, lido por ``total_da_busca``, o mesmo que a paginação usa) e a página 1 no
mesmo pedido, contra o da página 1 crua de ``TERMO`` (fixture ``brutos``): 815.783 em 18/12/2026.
"""
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from juscraper.courts._eproc.busca import Pagina, total_da_busca
from juscraper.courts.tjsc.client import TJSCScraper
from juscraper.courts.tjsc.download import LIMITE_DA_JANELA
from tests._baixar_um import baixar_um
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1


def _contagem(html: str) -> int | None:
    return total_da_busca(Pagina.ler(html))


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

    def test_filtro_tipo_documento(self, scraper: TJSCScraper) -> None:
        """Cada tipo traz só o seu: 981.883 monocráticas do tribunal em 24/12/2026, no inteiro teor.

        Sem a ementa, a monocrática só aparece na busca pelo inteiro teor.
        """
        tipo = "Decisões Monocráticas do Tribunal de Justiça"
        df = scraper.cjsg(TERMO, paginas=1, buscar_em="inteiro_teor", tipo_documento=tipo)
        assert set(df["tipo_documento"]) == {tipo}
        assert len(df) == 100

    def test_periodo_dividido_sai_inteiro_e_sem_repetidas(self, scraper: TJSCScraper) -> None:
        """A busca acima do limite se divide por data, e as janelas somam o total: 719 documentos em 26/12/2026."""
        periodo: dict[str, Any] = {"data_julgamento_inicio": "2025-03-10", "data_julgamento_fim": "2025-03-21"}
        total = total_da_pagina_1(_contagem, scraper.cjsg_download("dano moral", paginas=1, **periodo))
        ids = scraper.cjsg("dano moral", **periodo)["id_jurisprudencia"]
        assert ids.is_unique
        assert len(ids) == total > LIMITE_DA_JANELA

    def test_uma_instancia_por_vez(self, scraper: TJSCScraper, brutos: list) -> None:
        """As turmas numa busca e o tribunal na outra; a das duas traz também os documentos do primeiro grau."""
        turmas = scraper.cjsg_download(TERMO, paginas=1, segundo_grau=False)
        tribunal = scraper.cjsg_download(TERMO, paginas=1, turmas_recursais=False)
        assert set(scraper.cjsg_parse(turmas)["instancia"]) == {"turma_recursal"}
        assert set(scraper.cjsg_parse(tribunal)["instancia"]) == {"segundo_grau"}
        totais = [total_da_pagina_1(_contagem, busca) for busca in (turmas, tribunal)]
        assert min(totais) > 0
        assert sum(totais) <= total_da_pagina_1(_contagem, brutos)

    def test_baixar_acordaos(self, scraper: TJSCScraper, tmp_path: Path) -> None:
        """O inteiro teor sai pelas duas rotas: o id do eproc, da busca, e o de uma monocrática de 2010."""
        df = scraper.cjsg(TERMO, paginas=1).head(1)[["processo", "id_jurisprudencia"]]
        df = pd.concat([df, pd.DataFrame({"id_jurisprudencia": ["3594930"]})], ignore_index=True)
        caminho = baixar_um(scraper.baixar_acordaos, tmp_path, id_jurisprudencia=df["id_jurisprudencia"].iloc[0])
        baixados = scraper.baixar_acordaos(df, diretorio=tmp_path)
        assert baixados["motivo_falha"].isna().all()
        assert baixados["caminho_acordao"].iloc[0] == caminho
        assert all(Path(caminho).stat().st_size > 1000 for caminho in baixados["caminho_acordao"])

    def test_cjsg_publico(self, scraper: TJSCScraper) -> None:
        """Exercita o ``cjsg`` público ao vivo (os filtros acima vão por ``cjsg_download``)."""
        df = scraper.cjsg(TERMO, paginas=1, processo="5020554-95.2023.8.24.0008")
        assert set(df["processo"]) == {"5020554-95.2023.8.24.0008"}
