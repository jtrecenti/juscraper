"""Integration tests for the TJPB scraper."""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from juscraper.courts.tjpb.acordao import campo_do_registro, url_do_documento
from juscraper.courts.tjpb.client import TJPBScraper
from juscraper.courts.tjpb.download import _RESPOSTA
from tests._baixar_um import baixar_um
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1

PROCESSO = "0815435-18.2022.8.15.0001"
"""Processo com acórdão na busca por "dano moral" (conferido em 17/12/2026)."""


@pytest.mark.integration
class TestCJSGTJPB(CJSGComum):
    """Tests for cjsg of TJPB."""

    raspador = TJPBScraper
    colunas_minimas = ("processo", "ementa", "id_documento")

    def test_filtro_numero_processo(self, scraper: TJPBScraper) -> None:
        """A busca com ``numero_processo`` traz só esse processo.

        Com o campo errado (``nr_rocesso``), o servidor ignorava o filtro e a
        página 1 vinha com 10 processos quaisquer.
        """
        df = scraper.cjsg("dano moral", numero_processo=PROCESSO, paginas=1)
        assert set(df["processo"]) == {PROCESSO}

    # Filtros conferidos na auditoria de 17/12/2026 (#1127), com os ids do formulário do portal. A resposta não
    # traz a classe, o órgão, o relator, a origem nem o tipo da decisão, e a conferência é só pelo total
    # (``total`` da página 1 crua), contra o da página 1 crua de ``TERMO`` (fixture ``brutos``).

    def test_filtro_id_classe(self, scraper: TJPBScraper, brutos: list) -> None:
        """Classe 50, Apelação Cível."""
        com = scraper.cjsg_download(TERMO, paginas=1, id_classe="50")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)

    def test_id_que_nao_existe_avisa(self, scraper: TJPBScraper) -> None:
        """A API devolve zero, sem erro, para o id que não existe (26/12/2026)."""
        with pytest.warns(UserWarning, match="id_relator '999999' não está na lista do portal"):
            assert scraper.cjsg(TERMO, paginas=1, id_relator="999999").empty

    def test_filtro_id_orgao_julgador(self, scraper: TJPBScraper, brutos: list) -> None:
        """Órgão 6, 1ª Câmara Cível; o nome dá o mesmo total."""
        com = scraper.cjsg_download(TERMO, paginas=1, id_orgao_julgador="6")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        pelo_nome = scraper.cjsg_download(TERMO, paginas=1, id_orgao_julgador="1ª camara civel")
        pd.testing.assert_frame_equal(scraper.cjsg_parse(pelo_nome), scraper.cjsg_parse(com))
        assert total_da_pagina_1(_RESPOSTA, pelo_nome) == total_da_pagina_1(_RESPOSTA, com)

    def test_filtro_id_relator(self, scraper: TJPBScraper, brutos: list) -> None:
        com = scraper.cjsg_download(TERMO, paginas=1, id_relator="18")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        nome = "Maria de Fátima Moraes Bezerra Cavalcanti Maranhão"
        pelo_nome = scraper.cjsg_download(TERMO, paginas=1, id_relator=nome)
        pd.testing.assert_frame_equal(scraper.cjsg_parse(pelo_nome), scraper.cjsg_parse(com))
        assert total_da_pagina_1(_RESPOSTA, pelo_nome) == total_da_pagina_1(_RESPOSTA, com)

    def test_filtro_id_origem(self, scraper: TJPBScraper, brutos: list) -> None:
        """O padrão é ``"8,2"``; só ``"8"`` deixa poucos resultados (13 de 49.764 sem data, em 17/12/2026)."""
        com = scraper.cjsg_download(TERMO, paginas=1, id_origem="8")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)

    def test_filtro_decisoes(self, scraper: TJPBScraper, brutos: list) -> None:
        """``decisoes=True`` traz só as decisões monocráticas (140 de 744 em "dano moral", 17/12/2026)."""
        com = scraper.cjsg_download(TERMO, paginas=1, decisoes=True)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)

    def test_data_que_o_filtro_usa(self, scraper: TJPBScraper) -> None:
        """Com termo, o portal filtra por ``dt_ementa``; sem termo, por outra data (``dt_teor``), em 25/12/2026."""
        janela = {"data_julgamento_inicio": "2025-08-01", "data_julgamento_fim": "2025-08-31"}

        def na_janela(termo: str) -> pd.Series:
            datas = scraper.cjsg_parse(scraper.cjsg_download(termo, paginas=1, decisoes=True, **janela))
            assert len(datas) == 10
            return pd.to_datetime(datas["data_julgamento"]).between("2025-08-01", "2025-08-31")

        assert na_janela(TERMO).all()
        assert not na_janela("").all()

    def test_busca_sem_termo_traz_a_data_do_documento(self, scraper: TJPBScraper) -> None:
        """Dois dias com 20 monocráticas (9 e 11 em 25/12/2026), uma janela por dia; o registro confirma a data."""
        df = scraper.cjsg("", decisoes=True, data_julgamento_inicio="2025-08-16", data_julgamento_fim="2025-08-17")
        assert set(df["data_documento"]) == {date(2025, 8, 16), date(2025, 8, 17)}
        linha = df.iloc[0]
        url = url_do_documento(linha["id_documento"])
        resposta = scraper._request_with_retry("GET", url)  # noqa: SLF001 - o método público só dá o HTML
        assert campo_do_registro(resposta, linha["id_documento"], "dt_teor") == f"{linha['data_documento']:%d/%m/%Y}"

    def test_baixar_acordaos(self, scraper: TJPBScraper, tmp_path: Path) -> None:
        """O inteiro teor de um acórdão da busca e o de uma monocrática, da busca com ``decisoes``."""
        acordao = scraper.cjsg(TERMO, paginas=1).head(1)
        caminho = baixar_um(scraper.baixar_acordaos, tmp_path, id_documento=acordao["id_documento"].iloc[0])
        monocratica = scraper.cjsg(TERMO, paginas=1, decisoes=True).head(1)
        baixados = scraper.baixar_acordaos(pd.concat([acordao, monocratica], ignore_index=True), diretorio=tmp_path)
        assert baixados["motivo_falha"].isna().all()
        assert baixados["caminho_acordao"].iloc[0] == caminho
        assert all(Path(arquivo).stat().st_size > 1000 for arquivo in baixados["caminho_acordao"])
