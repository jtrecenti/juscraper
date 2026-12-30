"""Aviso de que parte das decisões do TJSP está só no eproc, que o ``cjpg`` e o ``cjsg`` do eSAJ não trazem (#164).

O aviso sai uma vez por busca quando o intervalo de julgamento chega ao primeiro
dia de eproc da instância: 31/03/2025 no ``cjpg`` e no Colégio Recursal,
21/07/2025 no segundo grau; com as duas instâncias, o padrão do ``cjsg``, vale o
primeiro. A busca que termina antes não avisa.
"""
import warnings
from datetime import date, timedelta

import pandas as pd
import pytest

import juscraper as jus
from juscraper.common.contagem_previa import TotalDeResultados
from juscraper.courts.tjsp.client import TJSPScraper
from juscraper.courts.tjsp.exceptions import DecisoesNoEprocWarning
from tests._helpers import datas_da_fonte


@pytest.fixture
def tjsp(tmp_path, mocker):
    """TJSP sem rede: o download e a leitura devolvem uma linha por janela."""
    for metodo, chave in (("cjpg", "processo"), ("cjsg", "cd_acordao")):
        mocker.patch.object(TJSPScraper, f"_{metodo}_baixar", return_value=str(tmp_path))
        mocker.patch.object(TJSPScraper, f"_{metodo}_parse", return_value=pd.DataFrame({chave: ["x"]}))
        mocker.patch.object(TJSPScraper, f"_{metodo}_count_only", return_value=7)
    return jus.scraper("tjsp", download_path=str(tmp_path))


def _avisos(chamada):
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        chamada()
    return [aviso for aviso in registro if issubclass(aviso.category, DecisoesNoEprocWarning)]


@pytest.mark.parametrize(
    ("metodo", "filtros", "inicio_do_eproc"),
    [
        ("cjpg", {}, date(2025, 3, 31)),
        ("cjsg", {}, date(2025, 3, 31)),
        ("cjsg", {"segundo_grau": False}, date(2025, 3, 31)),
        ("cjsg", {"turmas_recursais": False}, date(2025, 7, 21)),
        # Lido como o schema lê: ``"false"`` deixa as turmas de fora.
        ("cjsg", {"turmas_recursais": "false"}, date(2025, 7, 21)),
    ],
)
def test_avisa_uma_vez_a_busca_que_chega_ao_primeiro_dia_de_eproc(tjsp, metodo, filtros, inicio_do_eproc):
    def buscar_ate(fim):
        datas = datas_da_fonte(metodo, "esaj", {"data_julgamento_inicio": "01/01/2025", "data_julgamento_fim": fim})
        return _avisos(lambda: getattr(tjsp, metodo)(**datas, **filtros))

    assert buscar_ate(inicio_do_eproc - timedelta(days=1)) == []
    (aviso,) = buscar_ate(inicio_do_eproc)
    mensagem = str(aviso.message)
    assert f"desde {inicio_do_eproc:%d/%m/%Y}" in mensagem
    assert f"o {metodo} do eSAJ não as traz" in mensagem
    assert f'{metodo}(..., fonte="ambos")' in mensagem


@pytest.mark.parametrize("metodo", ["cjpg", "cjsg"])
@pytest.mark.parametrize("fonte", ["eproc", "ambos"])
@pytest.mark.parametrize("count_only", [False, True])
def test_busca_que_vai_ao_eproc_nao_avisa(tjsp, mocker, metodo, fonte, count_only):
    """Com ``fonte="eproc"`` ou ``"ambos"``, as decisões do eproc estão no resultado, e o aviso não sai."""
    mocker.patch.object(TJSPScraper, "_buscar_no_eproc", return_value=pd.DataFrame({"id_jurisprudencia": ["y"]}))
    mocker.patch.object(TJSPScraper, "_contar_no_eproc", return_value=TotalDeResultados(3))
    datas = datas_da_fonte(
        metodo, fonte, {"data_julgamento_inicio": "01/01/2025", "data_julgamento_fim": "30/11/2026"}
    )
    assert _avisos(lambda: getattr(tjsp, metodo)(fonte=fonte, count_only=count_only, **datas)) == []


@pytest.mark.parametrize("metodo", ["cjpg", "cjsg"])
def test_busca_sem_fim_vai_ate_hoje_e_avisa(tjsp, metodo):
    inicio = datas_da_fonte(metodo, "esaj", {"data_julgamento_inicio": date(2026, 1, 1)})
    assert len(_avisos(lambda: getattr(tjsp, metodo)("dano moral"))) == 1
    assert len(_avisos(lambda: getattr(tjsp, metodo)(**inicio))) == 1


@pytest.mark.parametrize("metodo", ["cjpg", "cjsg"])
def test_busca_dividida_em_janelas_avisa_uma_vez(tjsp, metodo):
    """As janelas do auto-chunk voltam ao template da família, e não ao ``fonte``; o aviso não se repete nelas."""
    datas = datas_da_fonte(
        metodo, "esaj", {"data_julgamento_inicio": "01/01/2023", "data_julgamento_fim": "30/06/2026"}
    )
    avisos = _avisos(lambda: getattr(tjsp, metodo)(**datas))
    assert len(avisos) == 1
    assert getattr(TJSPScraper, f"_{metodo}_baixar").call_count == 4


@pytest.mark.parametrize("metodo", ["cjpg", "cjsg"])
def test_contagem_tambem_avisa(tjsp, metodo):
    """O ``count_only`` conta só o que está no eSAJ."""
    datas = datas_da_fonte(
        metodo, "esaj", {"data_julgamento_inicio": "01/11/2026", "data_julgamento_fim": "30/11/2026"}
    )
    avisos = _avisos(lambda: getattr(tjsp, metodo)(count_only=True, **datas))
    assert len(avisos) == 1


def test_aviso_aponta_para_quem_chamou(tjsp):
    (aviso,) = _avisos(lambda: tjsp.cjpg(
        data_disponibilizacao_inicio="01/11/2026", data_disponibilizacao_fim="30/11/2026",
    ))
    assert aviso.filename == __file__
    assert issubclass(aviso.category, UserWarning)


def test_outro_tribunal_do_esaj_nao_avisa(tmp_path, mocker):
    tjms = jus.scraper("tjms", download_path=str(tmp_path))
    mocker.patch.object(type(tjms), "_cjpg_baixar", return_value=str(tmp_path))
    mocker.patch.object(type(tjms), "_cjpg_parse", return_value=pd.DataFrame({"processo": ["x"]}))
    assert _avisos(lambda: tjms.cjpg(
        "dano moral", data_disponibilizacao_inicio="01/11/2026", data_disponibilizacao_fim="30/11/2026",
    )) == []
