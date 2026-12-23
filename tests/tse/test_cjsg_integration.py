"""Testes ao vivo do ``cjsg`` do TSE: abrem o Chrome da máquina para o hCaptcha (precisam de rede e de tela)."""
import os
import sys
from datetime import date

import pytest

import juscraper as jus

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"),
        reason="o cjsg do TSE abre uma janela do Chrome, e esta máquina não tem tela",
    ),
]


def _data_br(texto: str) -> date:
    dia, mes, ano = map(int, texto.split("/"))
    return date(ano, mes, dia)


@pytest.fixture(scope="module")
def tse():
    pytest.importorskip("playwright", reason="o cjsg do TSE precisa do extra navegador")
    return jus.scraper("tse")


def test_cjsg_duas_paginas_do_tse(tse):
    df = tse.cjsg(
        "propaganda antecipada",
        paginas=[1, 2],
        tamanho_pagina=10,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/12/2024",
    )

    assert len(df) == 20
    assert df["codigo_decisao"].is_unique
    assert set(df["siglaTribunalJE"]) == {"TSE"}
    assert all(date(2024, 1, 1) <= valor <= date(2024, 12, 31) for valor in df["data_julgamento"])
    assert set(df["tipo_decisao"]) <= {"Acórdão", "Resolução", "Decisão sem resolução"}


def test_cjsg_de_um_tre_com_tipos_e_data_de_publicacao(tse):
    df = tse.cjsg(
        "abuso de poder",
        paginas=1,
        tamanho_pagina=20,
        tribunal="tre-sp",
        tipo_decisao=["Acórdão", "Decisão monocrática"],
        data_publicacao_inicio="01/02/2025",
        data_publicacao_fim="28/02/2025",
        buscar_em="inteiro_teor",
    )

    assert len(df) > 0
    assert set(df["siglaTribunalJE"]) == {"TRE-SP"}
    assert set(df["tipo_decisao"]) <= {"Acórdão", "Decisão monocrática"}
    # O filtro vale para alguma das publicações; ``data_publicacao`` é a primeira delas.
    for publicacoes in df["publicacoes"]:
        datas = [_data_br(p["dataPublicacao"]) for p in publicacoes if p["dataPublicacao"]]
        assert any(date(2025, 2, 1) <= data <= date(2025, 2, 28) for data in datas), datas


def test_cjsg_sem_resultado(tse):
    df = tse.cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert df.empty
