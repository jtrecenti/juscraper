import contextlib
import sqlite3
from typing import Any

import pandas as pd
import pytest
import requests

from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjdft.client import TJDFTScraper
from juscraper.utils.pagination.retomada import BANCO
from tests._filtros_ao_vivo import total_da_retomada


@pytest.mark.integration
def test_cjsg_basico():
    scraper = TJDFTScraper()
    df = scraper.cjsg(
        pesquisa="direito penal",
        paginas=1,
    )
    assert not df.empty
    assert "ementa" in df.columns
    assert "processo" in df.columns


@pytest.mark.integration
def test_cjsg_retomada_com_total_que_mudou_recomeca_e_da_a_coleta_de_agora(tmp_path, monkeypatch):
    """Ao vivo, o laço comum sem divisão: interrompida, e com outro total gravado, a retomada recomeça.

    A busca de datas passadas tem o total estável; o total da sessão anterior é trocado no manifesto, como se o
    portal tivesse mudado entre as sessões. A retomada pede a página 1 (o total de agora), tira da leitura as
    páginas gravadas (os arquivos ficam), baixa de novo as pedidas e dá a coleta sem retomada.
    """
    scraper = TJDFTScraper(sleep_time=0.5)
    busca: dict[str, Any] = {
        "pesquisa": "dano moral", "paginas": range(1, 4), "tamanho_pagina": 10,
        "data_julgamento_inicio": "2024-03-01", "data_julgamento_fim": "2024-03-31",
    }
    sem_retomada = scraper.cjsg(**busca)
    pedidas: list[int] = []
    cair = [True]
    original = scraper._request_with_retry  # noqa: SLF001 - a queda simulada entra no pedido do raspador

    def contar(*args, **kwargs):
        pedidas.append(kwargs["json"]["pagina"] + 1)
        if cair and pedidas[-1] == 3:
            raise requests.ConnectionError("queda simulada")
        return original(*args, **kwargs)

    monkeypatch.setattr(scraper, "_request_with_retry", contar)
    with pytest.raises(ColetaParcialError, match="mesma retomada="):
        scraper.cjsg(retomada=tmp_path, **busca)
    assert pedidas == [1, 2, 3]
    with contextlib.closing(sqlite3.connect(tmp_path / BANCO)) as con, con:
        con.execute("UPDATE partes SET n_resultados = n_resultados + 1 WHERE n_resultados IS NOT NULL")
    pedidas.clear()
    cair.clear()

    with pytest.warns(UserWarning, match=r"mudou de .*As 2 página\(s\) gravadas"):
        df = scraper.cjsg(retomada=tmp_path, **busca)

    assert pedidas == [1, 2, 3]  # a 1 conta e é a primeira da nova tentativa
    pd.testing.assert_frame_equal(df, sem_retomada)


# Filtros conferidos na auditoria de 17/12/2026 (#1127). A resposta não traz coluna que mostre o efeito deles
# (sinônimos do tesauro, espelho do acórdão, campos buscados), e a conferência é só pelo total, contra o da mesma
# busca sem o filtro. O ``cjsg_download`` devolve os registros sem o total, que vem da pasta de ``retomada``.


@pytest.fixture(scope="module")
def scraper_tjdft() -> TJDFTScraper:
    return TJDFTScraper()


@pytest.fixture(scope="module")
def total_dano_moral(scraper_tjdft: TJDFTScraper, tmp_path_factory: pytest.TempPathFactory) -> int:
    """Total de "dano moral" com os padrões (espelho e sinônimos ligados, só a ementa)."""
    pasta = tmp_path_factory.mktemp("dano_moral")
    return total_da_retomada(scraper_tjdft.cjsg_download("dano moral", paginas=1, retomada=pasta))


@pytest.mark.integration
def test_filtro_sinonimos(scraper_tjdft: TJDFTScraper, tmp_path):
    """Sem os sinônimos, o termo do tesauro perde as variantes: "CDC", 985 com e 651 sem (17/12/2026).

    O termo é outro porque "dano moral" não tem sinônimo no tesauro: dá o mesmo total com e sem.
    """
    com_sinonimos = total_da_retomada(scraper_tjdft.cjsg_download("CDC", paginas=1, retomada=tmp_path / "com"))
    sem = scraper_tjdft.cjsg_download("CDC", paginas=1, sinonimos=False, retomada=tmp_path / "sem")
    assert 0 < total_da_retomada(sem) < com_sinonimos


@pytest.mark.integration
def test_filtro_espelho(scraper_tjdft: TJDFTScraper, total_dano_moral: int, tmp_path):
    """Sem o espelho do acórdão na busca, o total cai (820 para 814 em 17/12/2026)."""
    pasta = scraper_tjdft.cjsg_download("dano moral", paginas=1, espelho=False, retomada=tmp_path)
    assert 0 < total_da_retomada(pasta) < total_dano_moral


@pytest.mark.integration
def test_filtro_buscar_em(scraper_tjdft: TJDFTScraper, total_dano_moral: int, tmp_path):
    """O inteiro teor soma campos à busca, e o total sobe (820 para 1.516 em 17/12/2026)."""
    pasta = scraper_tjdft.cjsg_download("dano moral", paginas=1, buscar_em="inteiro_teor", retomada=tmp_path)
    assert total_da_retomada(pasta) > total_dano_moral
