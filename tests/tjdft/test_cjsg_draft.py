import json
from typing import Any

import pandas as pd
import pytest
import requests

from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjdft.client import TJDFTScraper
from juscraper.utils.pagination.retomada import MANIFESTO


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
    manifesto = json.loads((tmp_path / MANIFESTO).read_text(encoding="utf-8"))
    (totais,) = manifesto["totais"].values()
    totais["n_resultados"] += 1  # a sessão anterior viu um processo a mais
    (tmp_path / MANIFESTO).write_text(json.dumps(manifesto), encoding="utf-8")
    pedidas.clear()
    cair.clear()

    with pytest.warns(UserWarning, match=r"mudou de .*As 2 página\(s\) gravadas"):
        df = scraper.cjsg(retomada=tmp_path, **busca)

    assert pedidas == [1, 2, 3]  # a 1 conta e é a primeira da nova tentativa
    pd.testing.assert_frame_equal(df, sem_retomada)
