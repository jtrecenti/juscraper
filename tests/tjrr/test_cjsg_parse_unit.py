"""Testes unitários da coluna ``tipo_decisao`` do parser cjsg do TJRR."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from bs4 import BeautifulSoup

from juscraper.courts.tjrr.download import _extract_cdata
from juscraper.courts.tjrr.parse import _LINHA_NO_ID_RE, cjsg_parse_manager
from tests._helpers import load_sample
from tests.tjrr._helpers import get_datatable_id


def _linhas(sample: str) -> BeautifulSoup:
    """As linhas do sample: a página 1 inteira, ou o ``update`` da tabela na resposta parcial."""
    html = load_sample("tjrr", f"cjsg/{sample}")
    if sample.endswith(".xml"):
        nome = "dataTablePesquisa2" if "monocraticas" in sample else "dataTablePesquisa"
        html = _extract_cdata(html, get_datatable_id(nome))
    return BeautifulSoup(html, "html.parser")


@pytest.mark.parametrize(
    ("sample", "esperado"),
    [
        ("step_02_search.html", ["acordao"] * 10 + ["monocratica"] * 10),
        ("step_03_pagina_02.xml", ["acordao"] * 10),
        ("step_04_pagina_02_monocraticas.xml", ["monocratica"] * 10),
    ],
)
def test_tipo_decisao_pelo_id_dos_botoes(sample, esperado):
    df = cjsg_parse_manager([str(_linhas(sample))])
    assert df["tipo_decisao"].tolist() == esperado
    assert df.columns[-1] == "tipo_decisao"


def test_tipo_decisao_ausente_avisa():
    """Linha sem botão com o id da tabela: ``tipo_decisao`` fica ``None``, com aviso."""
    soup = _linhas("step_03_pagina_02.xml")
    for tag in soup.find_all(id=_LINHA_NO_ID_RE):
        del tag["id"]
    with pytest.warns(UserWarning, match="10 de 10 linha"):
        df = cjsg_parse_manager([str(soup)])
    assert df["tipo_decisao"].isna().all()


@pytest.fixture
def single_page() -> pd.DataFrame:
    """Lido a cada teste: com ``scope="module"``, o mutmut ligaria ao parser só o primeiro que o pede."""
    return cjsg_parse_manager([load_sample("tjrr", "cjsg/single_page.html")])


@pytest.mark.parametrize(
    "esperado",
    [
        {
            "processo": "0831287-04.2020.8.23.0010",
            "classe": "AC - Apelação Cível",
            "relator": "TÂNIA VASCONCELOS",
            "orgao_julgador": "Câmara Cível",
            "instancia": "segundo_grau",
            "data_julgamento": date(2026, 11, 9),
            "data_publicacao": date(2026, 11, 9),
            "ementa": None,
            "inteiro_teor": None,
            "tipo_decisao": "monocratica",
        },
        {
            "processo": "0842011-28.2024.8.23.0010",
            "classe": "AC - Apelação Cível",
            "relator": "CRISTÓVÃO SUTER",
            "orgao_julgador": "Câmara Cível",
            "instancia": "segundo_grau",
            "data_julgamento": date(2026, 10, 6),
            "data_publicacao": date(2026, 10, 6),
            "ementa": None,
            "inteiro_teor": None,
            "tipo_decisao": "monocratica",
        },
    ],
    ids=["0831287", "0842011"],
)
def test_processo_em_segredo_de_justica_fica_com_a_classe(single_page, esperado):
    """No processo em segredo, a linha "Segredo de justiça" vem depois da classe e não a substitui."""
    linha = single_page[single_page["processo"] == esperado["processo"]].iloc[0]
    assert linha.where(linha.notna(), None).to_dict() == esperado
