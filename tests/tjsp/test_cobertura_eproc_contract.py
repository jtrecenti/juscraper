"""Aviso de que parte das decisões do TJSP está só no eproc, que o ``cjpg`` e o ``cjsg`` do eSAJ não trazem (#164).

O aviso sai uma vez por busca quando o intervalo de julgamento chega ao primeiro
dia de eproc da instância: 31/03/2025 no ``cjpg`` e no Colégio Recursal,
21/07/2025 no segundo grau. A busca que termina antes não avisa.
"""
import warnings
from datetime import date

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjsp.client import TJSPScraper
from juscraper.courts.tjsp.exceptions import DecisoesNoEprocWarning


@pytest.fixture
def tjsp(tmp_path, mocker):
    """TJSP sem rede: o download e a leitura devolvem uma linha por janela."""
    for metodo, chave in (("cjpg", "id_processo"), ("cjsg", "cd_acordao")):
        mocker.patch.object(TJSPScraper, f"{metodo}_download", return_value=str(tmp_path))
        mocker.patch.object(TJSPScraper, f"{metodo}_parse", return_value=pd.DataFrame({chave: ["x"]}))
        mocker.patch.object(TJSPScraper, f"_{metodo}_count_only", return_value=7)
    return jus.scraper("tjsp", download_path=str(tmp_path))


def _avisos(chamada):
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        chamada()
    return [str(aviso.message) for aviso in registro if issubclass(aviso.category, DecisoesNoEprocWarning)]


@pytest.mark.parametrize(
    ("metodo", "filtros", "inicio_do_eproc"),
    [
        ("cjpg", {}, "31/03/2025"),
        ("cjsg", {}, "21/07/2025"),
        ("cjsg", {"baixar_sg": False}, "31/03/2025"),
    ],
)
def test_busca_que_chega_ao_eproc_avisa_uma_vez(tjsp, metodo, filtros, inicio_do_eproc):
    avisos = _avisos(lambda: getattr(tjsp, metodo)(
        data_julgamento_inicio="01/01/2025", data_julgamento_fim="31/12/2025", **filtros,
    ))
    assert len(avisos) == 1
    assert f"desde {inicio_do_eproc}" in avisos[0]
    assert f"o {metodo} do eSAJ não as traz" in avisos[0]
    assert "#164" in avisos[0]


@pytest.mark.parametrize(
    ("metodo", "filtros", "fim"),
    [
        ("cjpg", {}, "30/03/2025"),
        ("cjsg", {}, "20/07/2025"),
        ("cjsg", {"baixar_sg": False}, "30/03/2025"),
    ],
)
def test_busca_que_termina_antes_do_eproc_nao_avisa(tjsp, metodo, filtros, fim):
    assert _avisos(lambda: getattr(tjsp, metodo)(
        data_julgamento_inicio="01/01/2025", data_julgamento_fim=fim, **filtros,
    )) == []


def test_segundo_grau_no_mes_em_que_so_o_colegio_recursal_estava_no_eproc(tjsp):
    """Entre 31/03 e 20/07/2025, o Colégio Recursal já decidia no eproc, e o segundo grau não."""
    junho = {"data_julgamento_inicio": "01/06/2025", "data_julgamento_fim": "30/06/2025"}
    assert _avisos(lambda: tjsp.cjsg(**junho)) == []
    assert len(_avisos(lambda: tjsp.cjsg(baixar_sg=False, **junho))) == 1


@pytest.mark.parametrize("metodo", ["cjpg", "cjsg"])
def test_busca_sem_fim_vai_ate_hoje_e_avisa(tjsp, metodo):
    assert len(_avisos(lambda: getattr(tjsp, metodo)("dano moral"))) == 1
    assert len(_avisos(lambda: getattr(tjsp, metodo)(data_julgamento_inicio=date(2026, 1, 1)))) == 1


@pytest.mark.parametrize("metodo", ["cjpg", "cjsg"])
def test_busca_dividida_em_janelas_avisa_uma_vez(tjsp, metodo):
    """As janelas do auto-chunk voltam pelo método público; o aviso não se repete nelas."""
    avisos = _avisos(lambda: getattr(tjsp, metodo)(
        data_julgamento_inicio="01/01/2023", data_julgamento_fim="30/06/2026",
    ))
    assert len(avisos) == 1
    assert getattr(TJSPScraper, f"{metodo}_download").call_count == 4


@pytest.mark.parametrize("metodo", ["cjpg", "cjsg"])
def test_contagem_tambem_avisa(tjsp, metodo):
    """O ``count_only`` conta só o que está no eSAJ."""
    avisos = _avisos(lambda: getattr(tjsp, metodo)(
        data_julgamento_inicio="01/11/2026", data_julgamento_fim="30/11/2026", count_only=True,
    ))
    assert len(avisos) == 1


def test_aviso_aponta_para_quem_chamou(tjsp):
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        tjsp.cjpg(data_julgamento_inicio="01/11/2026", data_julgamento_fim="30/11/2026")
    (aviso,) = [a for a in registro if issubclass(a.category, DecisoesNoEprocWarning)]
    assert aviso.filename == __file__
    assert issubclass(aviso.category, UserWarning)


def test_outro_tribunal_do_esaj_nao_avisa(tmp_path, mocker):
    tjms = jus.scraper("tjms", download_path=str(tmp_path))
    mocker.patch.object(type(tjms), "cjpg_download", return_value=str(tmp_path))
    mocker.patch.object(type(tjms), "cjpg_parse", return_value=pd.DataFrame({"id_processo": ["x"]}))
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        tjms.cjpg("dano moral", data_julgamento_inicio="01/11/2026", data_julgamento_fim="30/11/2026")
    assert not [a for a in registro if "eproc" in str(a.message)]
