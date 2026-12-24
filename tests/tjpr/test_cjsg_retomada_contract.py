"""Contrato da ``retomada=`` no cjsg do TJPR.

A tabela gravada de cada página é a do método público: ementas completas e as
linhas da Corte IDH só quando ``incluir_corte_idh`` está ligado, que entra na
identidade da pasta.
"""
import contextlib
import sqlite3

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError
from juscraper.courts.tjpr.inteiro_teor import SELECIONADAS_URL
from juscraper.utils.pagination.pasta import BANCO
from tests.tjpr._helpers import add_ementa_completa, add_home, add_search_page
from tests.tjpr._inteiro_teor_contract import ids_pedidos, pagina_das_selecionadas

PESQUISA = "dano moral"
PAGINAS = range(1, 3)


def _add_rede(*, falha_na_2: bool = False) -> None:
    add_home()
    add_search_page(PESQUISA, 1, "cjsg/results_normal_page_01.html")
    if falha_na_2:
        add_search_page(PESQUISA, 2, status=404)
    else:
        add_search_page(PESQUISA, 2, "cjsg/results_normal_page_02.html")
    add_ementa_completa(cidh=True)


def _sem_truncar(df: pd.DataFrame) -> bool:
    return not df["ementa"].dropna().str.contains("Leia mais|\\.\\.\\.$").any()


@responses.activate
@pytest.mark.parametrize("incluir_corte_idh", [False, True])
def test_retomada_grava_a_tabela_do_metodo_publico(mocker, tmp_path, incluir_corte_idh):
    """Parcial e tabela final trazem as ementas completas, e a retomada dá o mesmo DataFrame."""
    mocker.patch("time.sleep")
    tjpr = jus.scraper("tjpr", sleep_time=0)
    _add_rede()
    sem_retomada = tjpr.cjsg(PESQUISA, paginas=PAGINAS, incluir_corte_idh=incluir_corte_idh)
    assert _sem_truncar(sem_retomada)
    responses.reset()

    _add_rede(falha_na_2=True)
    with pytest.raises(ColetaParcialError) as erro:
        tjpr.cjsg(PESQUISA, paginas=PAGINAS, incluir_corte_idh=incluir_corte_idh, retomada=tmp_path)
    parcial = erro.value.resultado
    assert _sem_truncar(parcial)
    pd.testing.assert_frame_equal(parcial, sem_retomada.iloc[: len(parcial)].reset_index(drop=True))
    responses.reset()

    _add_rede()
    df = tjpr.cjsg(PESQUISA, paginas=PAGINAS, incluir_corte_idh=incluir_corte_idh, retomada=tmp_path)

    with contextlib.closing(sqlite3.connect(tmp_path / BANCO)) as con:
        sql = "SELECT numero FROM unidades WHERE ordem_tabela = 0 ORDER BY numero"
        gravadas = [linha[0] for linha in con.execute(sql)]
    assert gravadas == [1, 2]
    pd.testing.assert_frame_equal(df, sem_retomada)


@responses.activate
def test_pasta_com_corte_idh_serve_ao_parse_sem_ela(mocker, tmp_path):
    """A pasta coletada com a Corte IDH dá, no parse sem a opção, a tabela do ``cjsg`` sem ela."""
    mocker.patch("time.sleep")
    tjpr = jus.scraper("tjpr", sleep_time=0)
    _add_rede()
    sem_corte_idh = tjpr.cjsg(PESQUISA, paginas=PAGINAS)

    tjpr.cjsg(PESQUISA, paginas=PAGINAS, incluir_corte_idh=True, retomada=tmp_path)

    pd.testing.assert_frame_equal(tjpr.cjsg_parse(str(tmp_path)), sem_corte_idh)


@responses.activate
def test_pasta_do_download_recusa_incluir_corte_idh(mocker, tmp_path):
    """O ``cjsg_download`` grava sem a Corte IDH; pedi-la no parse da pasta levanta, em vez de sair sem ela."""
    mocker.patch("time.sleep")
    tjpr = jus.scraper("tjpr", sleep_time=0)
    _add_rede()
    sem_corte_idh = tjpr.cjsg(PESQUISA, paginas=PAGINAS)

    pasta = tjpr.cjsg_download(PESQUISA, paginas=PAGINAS, retomada=tmp_path)

    pd.testing.assert_frame_equal(tjpr.cjsg_parse(pasta), sem_corte_idh)
    with pytest.raises(ValueError, match="coletada sem as linhas da Corte IDH"):
        tjpr.cjsg_parse(pasta, incluir_corte_idh=True)
    # A outra opção é outra busca: a mesma pasta não a aceita.
    with pytest.raises(ValueError, match="incluir_corte_idh"):
        tjpr.cjsg(PESQUISA, paginas=PAGINAS, incluir_corte_idh=True, retomada=tmp_path)


@responses.activate
def test_retomada_continua_depois_do_bloqueio_nas_ementas(mocker, tmp_path):
    """O 403 do CloudFront nas ementas da página 2 não a grava; a chamada repetida pede só o que falta."""
    mocker.patch("time.sleep")
    tjpr = jus.scraper("tjpr", sleep_time=0)
    _add_rede()
    sem_retomada = tjpr.cjsg(PESQUISA, paginas=PAGINAS)
    responses.reset()

    add_home()
    add_search_page(PESQUISA, 1, "cjsg/results_normal_page_01.html")
    add_search_page(PESQUISA, 2, "cjsg/results_normal_page_02.html")
    primeiro_da_1 = sem_retomada["id_documento"][0]

    def bloquear_a_2(request):
        ids = ids_pedidos(request)
        if primeiro_da_1 in ids:
            return 200, {}, pagina_das_selecionadas(ids)
        return 403, {"Server": "CloudFront"}, ""

    responses.add_callback(
        responses.POST, SELECIONADAS_URL, bloquear_a_2, content_type="text/html; charset=UTF-8"
    )
    with pytest.raises(ColetaParcialError) as erro:
        tjpr.cjsg(PESQUISA, paginas=PAGINAS, retomada=tmp_path)
    assert isinstance(erro.value.__cause__, BotChallengeBlockedError)
    pd.testing.assert_frame_equal(erro.value.resultado, sem_retomada.iloc[:40].reset_index(drop=True))
    responses.reset()

    _add_rede()
    df = tjpr.cjsg(PESQUISA, paginas=PAGINAS, retomada=tmp_path)

    pd.testing.assert_frame_equal(df, sem_retomada)
    # A home, a página 1 (de onde sai o total) e a 2, com as ementas de cada uma.
    assert len(responses.calls) == 5
    responses.calls.reset()
    pd.testing.assert_frame_equal(tjpr.cjsg(PESQUISA, paginas=PAGINAS, retomada=tmp_path), sem_retomada)
    assert len(responses.calls) == 0
