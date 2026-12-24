"""O que outros testes usam de ``test_cjsg_auto_chunk_contract.py``, fora dele para não os acoplar."""

import pandas as pd

from juscraper.courts.tjsp.client import TJSPScraper

CHAVE = {"cjsg": "cd_acordao", "cjpg": "cd_documento"}


def _patch_pipeline(mocker, metodo, parse_side_effect=None):
    """Mock de ``_<metodo>_baixar`` (path), do parse (DataFrame) e de ``shutil.rmtree``.

    O ``_<metodo>_baixar`` baixa a janela única e cada janela da busca dividida, com a entrada validada.
    """
    download = mocker.patch.object(TJSPScraper, f"_{metodo}_baixar", return_value="/fake/path")
    if parse_side_effect is None:
        mocker.patch.object(TJSPScraper, f"_{metodo}_parse", return_value=pd.DataFrame({CHAVE[metodo]: ["x"]}))
    else:
        mocker.patch.object(TJSPScraper, f"_{metodo}_parse", side_effect=parse_side_effect)
    mocker.patch("juscraper.courts._esaj.janelas.shutil.rmtree")
    return download
