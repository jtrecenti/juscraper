"""Contrato do ``auto_chunk`` no cjsg e no cjpg do TJSP (issue #130).

Os dois métodos passam pelo mesmo laço de janelas do eSAJ; cada teste roda
nos dois, com a chave de deduplicação de cada um (``cd_acordao`` no cjsg,
``cd_documento``, a decisão, no cjpg). Mocka o download e o parse em vez de
``responses`` para isolar o roteamento; o caminho HTTP está em
``test_cjsg_contract.py``. O que é só do cjpg fica em
``test_cjpg_auto_chunk_contract.py``.

* ``auto_chunk=False`` em janela > 366 dias preserva o ``ValueError`` antigo.
* Janela curta = 1 download (noop), com as datas em ``DD/MM/AAAA``.
* Janela longa = N downloads + dedup pela chave do método.
* ``paginas`` em janela longa = ``ValueError``; em janela curta, chega ao download.
* ``auto_chunk`` não vaza para o download.
* ``data_publicacao_*`` (o TJSP não filtra por publicação) = ``TypeError`` antes de baixar.
"""

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjsp.client import TJSPScraper
from tests._helpers import assert_unknown_kwarg_raises

CHAVE = {"cjsg": "cd_acordao", "cjpg": "cd_documento"}
pytestmark = pytest.mark.parametrize("metodo", list(CHAVE))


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


def _consultar(tmp_path, metodo, **kwargs):
    return getattr(jus.scraper("tjsp", download_path=str(tmp_path)), metodo)("dano moral", **kwargs)


def test_auto_chunk_false_long_window_raises(tmp_path, metodo):
    with pytest.raises(ValueError, match="no máximo 1 ano"):
        _consultar(
            tmp_path, metodo, data_julgamento_inicio="01/01/2022", data_julgamento_fim="31/12/2024", auto_chunk=False
        )


def test_auto_chunk_default_short_window_is_noop(tmp_path, mocker, metodo):
    download = _patch_pipeline(mocker, metodo)
    publico = mocker.spy(TJSPScraper, f"_{metodo}_download")  # a janela única não volta ao pipeline do download

    df = _consultar(tmp_path, metodo, data_julgamento_inicio="2024-01-01", data_julgamento_fim="2024-12-31")

    assert download.call_count == 1
    assert publico.call_count == 0
    inp = download.call_args.args[0]
    assert (inp.data_julgamento_inicio, inp.data_julgamento_fim) == ("01/01/2024", "31/12/2024")
    assert inp.auto_chunk is True  # sai de kwargs antes do schema: a identidade da retomada não muda com ele
    assert list(df[CHAVE[metodo]]) == ["x"]


def test_auto_chunk_default_long_window_chunks_and_dedups(tmp_path, mocker, metodo):
    counter = {"i": 0}

    def fake_parse(_path):
        counter["i"] += 1
        return pd.DataFrame({CHAVE[metodo]: [f"unico-{counter['i']}", "compartilhado"]})

    download = _patch_pipeline(mocker, metodo, parse_side_effect=fake_parse)

    df = _consultar(tmp_path, metodo, data_julgamento_inicio="01/01/2022", data_julgamento_fim="31/12/2024")

    assert download.call_count == 3  # ~3 anos → 3 janelas
    # 3 únicos + 1 "compartilhado" (dedup remove duplicatas das janelas 2 e 3)
    assert len(df) == 4
    assert (df[CHAVE[metodo]] == "compartilhado").sum() == 1


def test_auto_chunk_default_long_window_with_paginas_raises(tmp_path, metodo):
    with pytest.raises(ValueError, match=r"auto_chunk.*paginas"):
        _consultar(
            tmp_path, metodo, paginas=range(1, 3), data_julgamento_inicio="01/01/2022", data_julgamento_fim="31/12/2024"
        )


def test_auto_chunk_default_short_window_with_paginas_ok(tmp_path, mocker, metodo):
    """Janela curta + ``paginas``: a divisão é noop, e ``paginas`` chega ao download."""
    download = _patch_pipeline(mocker, metodo)

    df = _consultar(
        tmp_path, metodo, paginas=range(1, 3), data_julgamento_inicio="01/01/2024", data_julgamento_fim="31/12/2024"
    )

    download.assert_called_once()
    assert download.call_args.args[0].paginas == range(1, 3)
    assert list(df[CHAVE[metodo]]) == ["x"]


def test_data_publicacao_long_window_raises_typeerror_immediately(tmp_path, mocker, metodo):
    """``data_publicacao_*`` + janela longa = ``TypeError`` antes de qualquer download.

    Os schemas do TJSP não herdam ``DataPublicacaoMixin``. Sem o sniff de
    schema upfront, o erro viria como N janelas falhando em ``UserWarning``.
    """
    download = _patch_pipeline(mocker, metodo)

    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjsp", download_path=str(tmp_path)), metodo),
        "data_publicacao_inicio",
        "dano moral",
        valor="01/03/2023",
        data_julgamento_inicio="01/01/2022",
        data_julgamento_fim="31/12/2024",  # > 366 dias -> chunked
    )

    download.assert_not_called()
