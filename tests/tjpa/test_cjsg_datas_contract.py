"""Contrato da saída de datas do ``cjsg`` do TJPA: a data que o índice não tem sai vazia.

O índice do BFF grava a data de julgamento ou de publicação que falta como a
época Unix, ``"1970-01-01"``, ou a manda ``null``; o filtro de data conta as
duas em 01/01/1970 (18/12/2026). Os samples ``dia_1970_julgamento_*.json``
são a página 1 desse dia, sem termo, nas duas formas.
"""
import json
from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts.tjpa.download import BASE_URL
from juscraper.courts.tjpa.parse import DATA_AUSENTE, cjsg_parse_manager
from tests._helpers import load_sample

_DATAS = ("data_julgamento", "data_publicacao", "data_documento")
_SAMPLES = sorted(Path(__file__).parent.joinpath("samples", "cjsg").glob("*.json"))


def _pagina(nome: str) -> dict:
    pagina: dict = json.loads(load_sample("tjpa", f"cjsg/{nome}"))
    return pagina


@pytest.mark.parametrize(("sample", "bruto"), [
    ("dia_1970_julgamento_texto.json", "1970-01-01"),
    ("dia_1970_julgamento_nulo.json", None),
])
@responses.activate
def test_dia_1970_sai_sem_data_de_julgamento(mocker, sample, bruto):
    """A string e o ``null`` do mesmo dia saem iguais: ``data_julgamento`` vazia; ``data_documento`` fica."""
    mocker.patch("time.sleep")
    pagina = _pagina(sample)
    assert {item["datajulgamento"] for item in pagina["data"]["content"]} == {bruto}
    responses.add(responses.POST, BASE_URL, json=pagina)

    df = jus.scraper("tjpa").cjsg("", paginas=1)

    assert len(df) == 25
    assert df["data_julgamento"].isna().all()
    assert df["data_documento"].notna().all()


def test_data_de_publicacao_em_1970_sai_vazia_e_a_real_fica():
    """``datapublicacao`` vem na mesma forma; a do sample ``nulo`` é real (2026) e passa."""
    pagina = _pagina("dia_1970_julgamento_nulo.json")
    itens = pagina["data"]["content"]
    itens[0]["datapublicacao"] = DATA_AUSENTE

    df = cjsg_parse_manager([pagina])

    assert pd.isna(df["data_publicacao"].iloc[0])
    assert df["data_publicacao"].iloc[1:].map(lambda data: data.year).eq(2026).all()


# ------------------------------------------------------------------ guarda

@pytest.mark.parametrize("sample", _SAMPLES, ids=lambda caminho: caminho.name)
def test_parse_nunca_entrega_1970(sample):
    """Guarda: nenhuma coluna de data do DataFrame traz o ano 1970, que no índice quer dizer data ausente.

    Varre todos os samples reais do ``cjsg``. Se ``data_documento`` passar a vir
    em 1970 num sample novo, este teste reprova: tratar também essa coluna em
    ``tjpa/parse.py`` (``_data``).
    """
    df = cjsg_parse_manager([json.loads(sample.read_text(encoding="utf-8"))])

    for coluna in _DATAS:
        anos = {data.year for data in df[coluna].dropna()}
        assert 1970 not in anos, f"{sample.name}: {coluna} entregou 1970"


@pytest.mark.parametrize("campo", ["datajulgamento", "datapublicacao"])
@pytest.mark.parametrize("bruto", [DATA_AUSENTE, f"{DATA_AUSENTE}T00:00:00", None])
def test_parse_da_data_ausente_em_qualquer_forma_sai_vazio(campo, bruto):
    pagina = _pagina("results_normal_page_01.json")
    pagina["data"]["content"][0][campo] = bruto

    df = cjsg_parse_manager([pagina])

    coluna = {"datajulgamento": "data_julgamento", "datapublicacao": "data_publicacao"}[campo]
    assert pd.isna(df[coluna].iloc[0])
