"""Offline contract tests for TJPA cjsg.

TJPA's BFF paginates 0-based: user-facing ``paginas=1`` sends ``page=0``.
The contract asserts both the DataFrame schema and the JSON payload — in
particular that the 0-based conversion actually happens on the wire.
"""
import json

import pandas as pd
import pytest
import responses

import juscraper as jus
from tests._helpers import load_sample, relogio_do_intervalo
from tests.tjpa._cjsg_contract import _add_page


@pytest.mark.parametrize(("paginas", "n_pausas"), [(1, 0), (range(1, 3), 1), ([2, 1, 3], 2)])
@responses.activate
def test_cjsg_download_pausa_so_entre_requisicoes(mocker, paginas, n_pausas):
    """Uma pausa de 1 s antes de cada requisição depois da primeira; nenhuma depois da última."""
    pausas = relogio_do_intervalo(mocker)
    # Uma página diferente para cada pedido: a conferência recusa a que repete outra.
    for pagina, sample in enumerate(("results_normal_page_01", "results_normal_page_02", "single_page"), start=1):
        _add_page("dano moral", pagina, f"cjsg/{sample}.json")

    jus.scraper("tjpa").cjsg_download("dano moral", paginas=paginas)

    assert pausas == [1] * n_pausas


@pytest.mark.parametrize(("sample", "sem_ementa"), [
    ("cjsg/single_page.json", 4),
    ("cjsg/results_normal_page_01.json", 6),
])
@responses.activate
def test_cjsg_decisao_sem_ementa_sai_ausente(mocker, sample, sem_ementa):
    """Monocrática com ``ementatextopuro`` vazio sai com ementa ausente, não ``""``."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, sample)
    itens = json.loads(load_sample("tjpa", sample))["data"]["content"]

    df = jus.scraper("tjpa").cjsg("dano moral", paginas=1)

    assert len(df) == len(itens)
    for ementa, item in zip(df["ementa"], itens, strict=True):
        if item["ementatextopuro"].strip():
            assert isinstance(ementa, str)
            assert ementa
        else:
            assert pd.isna(ementa)
            assert item["tipo"] == "Decisão Monocrática"
    assert df["ementa"].isna().sum() == sem_ementa
