"""``auto_chunk`` no cjsg do TJAC: os filtros de publicação vão em cada janela da divisão.

A divisão vive em ``EsajSearchScraper.cjsg`` (família compartilhada); a
divisão, a deduplicação e o ``auto_chunk=False`` têm contrato em
``tests/tjsp/test_cjsg_auto_chunk_contract.py`` e, contra a regra de janela do
servidor, em ``tests/test_esaj_auto_chunk_limite_ano.py``. O TJSP não filtra
por publicação: o TJAC é o caso dela.
"""
import pandas as pd

import juscraper as jus
from juscraper.courts.tjac.client import TJACScraper


def test_data_publicacao_reinjected_in_each_window(tmp_path, mocker):
    """`data_publicacao_*` deve aparecer nos kwargs de cada janela do chunked.

    Probe empirico (TJAC cjsg, 2026-04) confirmou que o backend AND'a
    julgamento + publicacao. Sem re-injetar, o filtro de publicacao seria
    silenciosamente descartado quando o usuario combina janela longa de
    julgamento com filtro curto de publicacao.
    """
    download = mocker.patch.object(TJACScraper, "_cjsg_baixar", return_value="/fake/path")
    mocker.patch.object(TJACScraper, "_cjsg_parse", return_value=pd.DataFrame({"cd_acordao": ["x"]}))
    mocker.patch("juscraper.courts._esaj.janelas.shutil.rmtree")

    scraper = jus.scraper("tjac", download_path=str(tmp_path))
    scraper.cjsg(
        "dano moral",
        data_julgamento_inicio="01/01/2022",
        data_julgamento_fim="31/12/2024",  # ~3 anos -> 3 janelas
        data_publicacao_inicio="01/03/2023",
        data_publicacao_fim="30/06/2023",
    )

    assert download.call_count == 3
    # As 3 chamadas preservam os filtros de publicacao na integra.
    for call in download.call_args_list:
        janela = call.args[0]  # a entrada de cada janela
        assert janela.data_publicacao_inicio == "01/03/2023"
        assert janela.data_publicacao_fim == "30/06/2023"
