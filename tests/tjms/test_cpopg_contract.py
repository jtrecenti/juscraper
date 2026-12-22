"""Contratos offline do ``cpopg`` do TJMS: a busca com o reCAPTCHA v3 e o intervalo entre as buscas.

Os samples são de ``tests/fixtures/capture/tjms.py`` (``capture_cpopg``): a
busca pelo CNJ em ``cpopg5/search.do``, que cai direto na página do processo
com todas as movimentações, as pastas dos documentos públicos e a página da
consulta com o aviso da recusa do reCAPTCHA. O Chrome do reCAPTCHA é trocado
por :class:`_FabricaFalsa`, que conta os tokens.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ExtraAusenteError
from juscraper.core.failures import motivo_falha_ou_inesperada
from juscraper.courts._esaj.pasta import documentos_vinculados
from juscraper.courts._esaj.tentativas import falha_passageira
from juscraper.courts.tjms import client
from juscraper.courts.tjms.client import INTERVALO_DEPOIS_DA_RECUSA, INTERVALO_MINIMO_DA_BUSCA
from juscraper.courts.tjms.recaptcha import FabricaDeTokens, RecaptchaRecusadoError
from tests._helpers import PDF_FALSO, chamadas_para, load_sample, params_enviados, rotas_enviadas
from tests.fixtures.capture.tjms import CPOPG_CNJ
from tests.tjms._cpopg_contract import (
    BASE,
    ROTA_DOCUMENTO,
    _FabricaFalsa,
    instalar_fabrica_falsa,
    registrar_busca,
    registrar_documento,
    registrar_uuid,
)

# Outro processo do mesmo foro, para o lote de dois; a busca responde com o mesmo sample.
OUTRO_CNJ = "0805460-19.2023.8.12.0001"


@pytest.fixture(autouse=True)
def fabrica(monkeypatch: pytest.MonkeyPatch) -> type[_FabricaFalsa]:
    """A fábrica falsa, zerada, e o ritmo das buscas sem a busca de outro teste."""
    return instalar_fabrica_falsa(monkeypatch)


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_busca_leva_o_token_e_o_uuid_e_le_o_processo(fabrica, tmp_path):
    """Um ``uuidCaptcha`` e um token por busca, antes dela; a página já traz as movimentações."""
    registrar_uuid()
    registrar_busca(CPOPG_CNJ, "token-1")

    tabelas = jus.scraper("tjms", download_path=str(tmp_path)).cpopg(CPOPG_CNJ)

    basicos = tabelas["basicos"]
    assert basicos[["id_processo", "motivo_falha"]].values.tolist() == [[CPOPG_CNJ, None]]
    assert basicos["classe"].tolist() == ["Procedimento Comum Cível"]
    assert len(tabelas["movimentacoes"]) > 20
    assert len(tabelas["partes"]) >= 2
    assert rotas_enviadas() == ["captchaControleAcesso.do", "search.do"]
    assert (fabrica.abertas, fabrica.fechadas, fabrica.tokens) == (1, 1, 1)


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_download_pecas_baixa_os_documentos_publicos(tmp_path):
    """Os documentos do TJMS abrem por ``cpopg5/``, na sessão que abriu o processo."""
    registrar_uuid()
    registrar_busca(CPOPG_CNJ, "token-1")
    documentos = [
        doc.cd_documento for doc in documentos_vinculados(load_sample("tjms", "cpopg/search.html")) if doc.publico
    ]
    assert documentos
    for cd_documento in documentos:
        registrar_documento(cd_documento)
    diretorio = tmp_path / "pecas"

    tabelas = jus.scraper("tjms", download_path=str(tmp_path / "download")).cpopg(
        CPOPG_CNJ, download_pecas=True, diretorio=diretorio,
    )

    assert [params_enviados(r)["cdDocumento"] for r in chamadas_para(ROTA_DOCUMENTO)] == documentos
    caminhos = tabelas["movimentacoes"]["caminho_documento"].dropna().unique()
    assert len(caminhos) == len(documentos)
    assert all(Path(caminho).is_relative_to(diretorio) for caminho in caminhos)
    assert all(Path(caminho).read_bytes() == PDF_FALSO for caminho in caminhos)


@responses.activate
def test_buscas_seguidas_esperam_o_intervalo_minimo(fabrica, tmp_path, pausas):
    """O ``sleep_time`` padrão (1 s) não vale para a busca: o reCAPTCHA recusa as próximas demais."""
    registrar_uuid()
    registrar_busca(CPOPG_CNJ, "token-1")
    registrar_busca(OUTRO_CNJ, "token-2")

    jus.scraper("tjms", download_path=str(tmp_path)).cpopg([CPOPG_CNJ, OUTRO_CNJ])

    # O relógio do teste só anda o que se dorme: 1 s do intervalo do lote e o que falta para os 8 s.
    assert sum(pausas) == pytest.approx(INTERVALO_MINIMO_DA_BUSCA)
    assert fabrica.tokens == 2


@responses.activate
def test_sleep_time_maior_vale_no_lugar_do_intervalo_minimo(tmp_path, pausas):
    registrar_uuid()
    registrar_busca(CPOPG_CNJ, "token-1")
    registrar_busca(OUTRO_CNJ, "token-2")

    jus.scraper("tjms", download_path=str(tmp_path), sleep_time=20).cpopg([CPOPG_CNJ, OUTRO_CNJ])

    assert 20 in pausas
    assert INTERVALO_MINIMO_DA_BUSCA not in pausas


@responses.activate
def test_intervalo_vale_entre_raspadores_e_chamadas(tmp_path, pausas):
    """O reCAPTCHA dá nota à máquina: o raspador novo também espera a busca do anterior."""
    registrar_uuid()
    registrar_busca(CPOPG_CNJ, "token-1")
    registrar_busca(CPOPG_CNJ, "token-2")

    jus.scraper("tjms", download_path=str(tmp_path / "a")).cpopg(CPOPG_CNJ)
    jus.scraper("tjms", download_path=str(tmp_path / "b")).cpopg(CPOPG_CNJ)

    assert INTERVALO_MINIMO_DA_BUSCA in pausas


@responses.activate
def test_recusa_repete_com_token_novo_e_espera_mais(fabrica, tmp_path, pausas):
    """A busca recusada repete com outro token, 30 s depois; a que passa volta ao intervalo mínimo."""
    registrar_uuid()
    registrar_busca(CPOPG_CNJ, "token-1", "cpopg/search_recaptcha_recusado.html")
    registrar_busca(CPOPG_CNJ, "token-2")

    tabelas = jus.scraper("tjms", download_path=str(tmp_path)).cpopg(CPOPG_CNJ)

    assert tabelas["basicos"]["motivo_falha"].tolist() == [None]
    assert fabrica.tokens == 2
    # 1 s da nova tentativa e o que falta para os 30 s.
    assert sum(pausas) == pytest.approx(INTERVALO_DEPOIS_DA_RECUSA)
    assert not fabrica.ritmo.recusou


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_recusa_em_todas_as_tentativas_sai_captcha_esgotado_com_aviso_claro(fabrica, tmp_path):
    registrar_uuid()
    for numero in range(1, 6):
        registrar_busca(CPOPG_CNJ, f"token-{numero}", "cpopg/search_recaptcha_recusado.html")

    # O aviso genérico das falhas também sai; os dois começam por ``TJMSScraper.cpopg``.
    with pytest.warns(UserWarning, match=r"^TJMSScraper\.cpopg: ") as avisos:
        tabelas = jus.scraper("tjms", download_path=str(tmp_path)).cpopg(CPOPG_CNJ)

    assert tabelas["basicos"][["id_processo", "motivo_falha"]].values.tolist() == [[CPOPG_CNJ, "captcha_esgotado"]]
    assert fabrica.tokens == 5
    mensagens = [str(aviso.message) for aviso in avisos]
    do_recaptcha = [m for m in mensagens if "reCAPTCHA do TJMS recusou todas as tentativas" in m]
    assert len(do_recaptcha) == 1
    assert CPOPG_CNJ in do_recaptcha[0]
    assert f"espera {INTERVALO_MINIMO_DA_BUSCA:.0f} s entre as buscas" in do_recaptcha[0]
    assert "rode uma consulta por vez" in do_recaptcha[0]


def test_recusa_explica_o_intervalo_na_mensagem():
    assert RecaptchaRecusadoError.na_pagina(load_sample("tjms", "cpopg/search_recaptcha_recusado.html"))
    assert not RecaptchaRecusadoError.na_pagina(load_sample("tjms", "cpopg/search.html"))
    erro = RecaptchaRecusadoError(CPOPG_CNJ, 8, 30)
    assert "o juscraper espera 8 s entre elas e 30 s depois de uma recusa" in str(erro)
    assert "outra consulta ao TJMS está somando buscas" in str(erro)
    assert falha_passageira(erro)
    assert motivo_falha_ou_inesperada(erro) == "captcha_esgotado"


@responses.activate
def test_sem_playwright_levanta_antes_de_qualquer_pedido(monkeypatch, tmp_path):
    """Sem o extra ``navegador``, o erro sai antes da busca, e não como falha de cada processo."""
    monkeypatch.setattr(client, "FabricaDeTokens", FabricaDeTokens)
    monkeypatch.setitem(sys.modules, "playwright", None)

    with pytest.raises(ExtraAusenteError, match=r"^TJMS: o cpopg precisa do pacote opcional `playwright`"):
        jus.scraper("tjms", download_path=str(tmp_path)).cpopg(CPOPG_CNJ)

    assert not responses.calls


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_uuid_ausente_e_pagina_inesperada(tmp_path):
    responses.add(responses.POST, f"{BASE}cpopg5/captchaControleAcesso.do", json={})

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        tabelas = jus.scraper("tjms", download_path=str(tmp_path)).cpopg(CPOPG_CNJ)

    assert tabelas["basicos"]["motivo_falha"].tolist() == ["resposta_inesperada"]
    assert not chamadas_para("search.do")
