"""Contrato da máquina sem Chrome, Chromium nem Edge, nos tribunais que geram o token do CAPTCHA nele.

O portal não bloqueou nada: sobe o ``NavegadorIndisponivelError``, que diz o
que instalar, em vez do ``TokenDoCaptchaError`` ou de linhas com
``bloqueio_anti_bot``. O Chrome que abre e falha continua bloqueio
(``tests/core/test_token_no_navegador.py``).
"""
from collections.abc import Callable
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.core.exceptions import ColetaParcialError, NavegadorIndisponivelError
from juscraper.core.token_no_navegador import TokenNoNavegadorMixin
from tests._baixar_um import baixar_um
from tests._esaj._cpopg_familia_contract import registrar_uuid
from tests._esaj._cposg_familia_contract import registrar_sem_cposg
from tests._helpers import classe_da_sigla, tirar_os_navegadores, trocar_o_chrome_dos_tokens
from tests.fixtures.capture._esaj_cpopg import cnj_ficticio
from tests.tjgo._acordao_contract import IDS, RECUSADO, pedidos, registrar, tabela

pytestmark = pytest.mark.usefixtures("pausas")

CNJS = [cnj_ficticio(sequencial, 2024, "12", "0001") for sequencial in (1, 2)]

COLETAS: dict[str, Callable[[Any], object]] = {
    "tse": lambda tse: tse.cjsg("propaganda antecipada", paginas=1),
    "tjgo": lambda tjgo: tjgo.cjsg("dano moral", paginas=1),
    "tjms": lambda tjms: tjms.cpopg(CNJS),
}


def test_todo_raspador_que_gera_token_no_navegador_esta_no_contrato():
    assert set(COLETAS) == {s for s in _SCRAPERS if issubclass(classe_da_sigla(s), TokenNoNavegadorMixin)}


@responses.activate
@pytest.mark.parametrize(
    ("navegador", "mensagem"),
    [(None, "Instale um deles"), ("/nao/existe/chrome", "nao encontrado: /nao/existe/chrome")],
    ids=["nenhum_instalado", "informado_inexistente"],
)
@pytest.mark.parametrize("sigla", COLETAS)
def test_sem_navegador_a_coleta_diz_o_que_instalar(sigla, navegador, mensagem, tmp_path, mocker):
    tirar_os_navegadores(mocker)
    registrar_uuid("tjms")

    with (
        jus.scraper(sigla, navegador=navegador, download_path=str(tmp_path)) as raspador,
        pytest.raises(NavegadorIndisponivelError, match=mensagem) as erro,
    ):
        COLETAS[sigla](raspador)

    assert erro.value.tribunal == sigla.upper()
    assert f'jus.scraper("{sigla}", navegador=...)' in str(erro.value)
    # Nenhuma busca saiu: só o TJMS pede antes o ``uuidCaptcha`` da sessão.
    assert len(responses.calls) == (1 if sigla == "tjms" else 0)


@responses.activate
def test_tjgo_baixar_acordao_que_pede_token_diz_o_que_instalar(tmp_path, mocker):
    tirar_os_navegadores(mocker)
    registrar(IDS[0], RECUSADO)

    with pytest.raises(NavegadorIndisponivelError, match="Instale um deles"):
        baixar_um(jus.scraper("tjgo", sleep_time=0).baixar_acordaos, tmp_path, id_arquivo=IDS[0])


@responses.activate
def test_tjgo_lote_sem_retomada_nao_pede_de_novo_o_pdf_ja_baixado(tmp_path, mocker):
    """O segundo arquivo pede token: a tabela se perde, mas o primeiro PDF fica no destino."""
    tirar_os_navegadores(mocker)
    registrar(IDS[0])
    registrar(IDS[1], RECUSADO)
    tjgo = jus.scraper("tjgo", sleep_time=0)

    with pytest.raises(NavegadorIndisponivelError):
        tjgo.baixar_acordaos(tabela(*IDS[:2]), diretorio=tmp_path)

    trocar_o_chrome_dos_tokens(mocker)
    registrar(IDS[1], token="token-1")
    df = jus.scraper("tjgo", sleep_time=0).baixar_acordaos(tabela(*IDS[:2]), diretorio=tmp_path)

    assert df["motivo_falha"].isna().all()
    assert [id_arquivo for id_arquivo, _ in pedidos()].count(IDS[0]) == 1


@responses.activate
def test_tjgo_lote_com_retomada_entrega_o_parcial(tmp_path, mocker):
    tirar_os_navegadores(mocker)
    registrar(IDS[0])
    registrar(IDS[1], RECUSADO)

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tjgo", sleep_time=0).baixar_acordaos(
            tabela(*IDS[:2]), diretorio=tmp_path / "pdfs", retomada=tmp_path / "retomada"
        )

    assert isinstance(erro.value.__cause__, NavegadorIndisponivelError)
    parcial = erro.value.resultado
    assert isinstance(parcial, pd.DataFrame)
    assert parcial["id_arquivo"].tolist() == [IDS[0]]


@responses.activate
def test_tjms_vinculos_entrega_o_2o_grau_ja_consultado(tmp_path, mocker):
    """Só a consulta de 1º grau pede token, e ela vem depois da de 2º grau, que não se perde."""
    tirar_os_navegadores(mocker)
    registrar_uuid("tjms")
    registrar_sem_cposg("tjms", CNJS[0])

    with pytest.raises(ColetaParcialError, match="Instale um deles") as erro:
        jus.scraper("tjms", sleep_time=0, download_path=str(tmp_path)).vinculos(CNJS[0])

    assert isinstance(erro.value.__cause__, NavegadorIndisponivelError)
    assert set(erro.value.resultado["fonte"]) == {"cposg"}
