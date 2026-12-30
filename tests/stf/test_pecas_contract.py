"""Contratos offline das peças do STF: ``listar_pecas``, ``baixar_pecas``."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, ExtraAusenteError, PaginaInesperadaError, WafChallengeError
from juscraper.core.failures import EntradaInvalidaError
from juscraper.core.waf import WAF_COOKIE
from juscraper.courts.stf.pecas import (
    BUSCA_POR_NUMERO_URL,
    COLUNAS_PECAS,
    VISUALIZADOR_URL,
    PecaIndisponivelError,
    incidente_da_resposta,
    ler_pedido,
    parse_pecas,
)
from tests._baixar_um import baixar_um
from tests._helpers import load_sample_bytes, relogio_do_intervalo, resposta_falsa
from tests.stf._pecas import (
    INCIDENTE,
    INCIDENTE_INEXISTENTE,
    PDF,
    registrar_autos,
    registrar_busca,
    registrar_desafio,
    registrar_peca,
    url_da_peca,
)

pytestmark = pytest.mark.usefixtures("pausas")

VOLUME = "13509203"
DECISAO = "13120546"
SEM_PECA = "Ausência de peça eletrônica ou visualização restrita."
EXCLUIDA = "Petição inicial (Documento excluído: 30/08/2017)"


@pytest.fixture
def token(mocker):
    """O cookie do WAF sem navegador."""
    return mocker.patch("juscraper.courts.stf.client.obter_waf_token", return_value="token-novo")


@responses.activate
def test_uma_linha_por_peca_com_grupo_e_situacao():
    registrar_autos()

    df = jus.scraper("stf").listar_pecas(INCIDENTE)

    assert list(df.columns) == COLUNAS_PECAS
    assert set(df["processo"]) == {"ADI 3220"}
    assert set(df["incidente"]) == {INCIDENTE}
    assert df[["grupo", "titulo", "situacao"]].astype(object).where(df.notna(), None).to_numpy().tolist() == [
        [None, EXCLUIDA, "excluida"],
        [None, "Volume", "disponivel"],
        [None, "Decisão monocrática", "disponivel"],
        [None, "Certidão de publicação - ref. decisão 28/6/2017", "disponivel"],
        [None, "Certidão de trânsito em julgado - Certidão de trânsito em julgado", "disponivel"],
        [None, "Certidão de trânsito em julgado - Termo de remessa", "disponivel"],
        ["ADI-MC", SEM_PECA, "indisponivel"],
        ["Petição (67804/2005)", SEM_PECA, "indisponivel"],
        ["Petição (72428/2004)", SEM_PECA, "indisponivel"],
        ["Protocolo (59460/2004)", EXCLUIDA, "excluida"],
        ["Petição (73709/2004)", SEM_PECA, "indisponivel"],
    ]
    disponiveis = df["situacao"] == "disponivel"
    assert df.loc[disponiveis, "url_peca"].iloc[0] == url_da_peca(VOLUME)
    assert df.loc[disponiveis, "id_peca"].iloc[0] == VOLUME
    assert df.loc[~disponiveis, ["id_peca", "url_peca"]].isna().all(axis=None)
    assert df["motivo_falha"].isna().all()


@pytest.mark.parametrize("entrada", ["ADI 3220", "adi/3.220", "ADI3220", " ADI 0003220 "])
@responses.activate
def test_classe_e_numero_viram_o_incidente(entrada):
    registrar_busca("ADI", "3220", status=302, headers={"Location": f"detalhe.asp?incidente={INCIDENTE}"})
    registrar_autos()

    df = jus.scraper("stf").listar_pecas([entrada])

    assert len(df) == 11
    assert set(df["incidente"]) == {INCIDENTE}


def test_classe_vai_com_as_minusculas_que_o_portal_exige():
    """Em 23/12/2026, ``RCL``, ``PET``, ``INQ`` e ``RVC`` davam "Processo não encontrado"."""
    lidas = [ler_pedido(f"{classe} 1") for classe in ("RCL", "pet", "INQ", "rvc", "hc", "Re", "xyz")]

    # A que não está na lista de siglas vai em maiúsculas: quem diz se ela existe é o portal.
    assert [pedido.classe for pedido in lidas if pedido] == ["Rcl", "Pet", "Inq", "RvC", "HC", "RE", "XYZ"]


@responses.activate
def test_falhas_viram_linha_e_o_lote_segue():
    registrar_busca("ADI", "999999", body=load_sample_bytes("stf", "listar_pecas/busca_nao_encontrado.html"))
    registrar_busca("XYZ", "1", body=b"")  # classe que não existe: o portal responde sem corpo
    registrar_busca("ADI", "1", body=b"<html>outra coisa</html>")
    registrar_autos(INCIDENTE_INEXISTENTE, "nao_localizado.html")
    registrar_autos()
    entradas = ["ADI 999999", "XYZ 1", "ADI 1", INCIDENTE_INEXISTENTE, None, "0000564-95.2025.8.26.0068", INCIDENTE]

    with pytest.warns(UserWarning, match=r"6 consulta\(s\) de peças"):
        df = jus.scraper("stf").listar_pecas(entradas)

    falhas = df[df["motivo_falha"].notna()]
    assert falhas["motivo_falha"].tolist() == [
        "nao_encontrado", "nao_encontrado", "resposta_inesperada", "nao_encontrado", "entrada_invalida",
        "entrada_invalida",
    ]
    assert falhas["processo"].where(falhas["processo"].notna(), None).tolist() == entradas[:-1]
    assert len(df) == 6 + 11


def test_entrada_invalida_nao_pede_nem_espera(mocker):
    entradas: list[Any] = ["abc", None, float("nan")]
    pausas = relogio_do_intervalo(mocker)

    with responses.RequestsMock() as rsps, pytest.warns(UserWarning, match=r"\(vazio\): entrada_invalida"):
        df = jus.scraper("stf", sleep_time=3).listar_pecas(entradas)

    assert not rsps.calls
    assert pausas == []
    assert set(df["motivo_falha"]) == {"entrada_invalida"}


def test_incidente_solto_como_numero_diz_como_passar():
    solto: Any = 2224694
    with pytest.raises(TypeError, match='passe como texto \\("2224694"\\) ou numa lista'):
        jus.scraper("stf").listar_pecas(solto)


@responses.activate
def test_sleep_time_separa_todos_os_pedidos(mocker):
    pausas = relogio_do_intervalo(mocker)
    registrar_busca("ADI", "3220", status=302, headers={"Location": f"detalhe.asp?incidente={INCIDENTE}"})
    registrar_autos()

    jus.scraper("stf", sleep_time=3).listar_pecas(["ADI 3220", INCIDENTE])

    assert pausas == [3, 3]


def test_link_fora_do_formato_sai_indisponivel_sem_derrubar_o_processo():
    html = load_sample_bytes("stf", "listar_pecas/adi_3220.html").decode("cp1252")
    html = html.replace(url_da_peca(VOLUME), "/outro/endereco", 1)
    assert "/outro/endereco" in html

    df = pd.DataFrame(parse_pecas(html, INCIDENTE))

    volume = df[df["titulo"] == "Volume"].iloc[0]
    assert volume["situacao"] == "indisponivel"
    assert pd.isna(volume["url_peca"])
    assert (df["situacao"] == "disponivel").sum() == 4


def test_processo_sem_pecas_sai_numa_linha_sem_titulo():
    html = (
        '<table id="tdTree"><tr><td><img id="serverTree:0:t2"></td>'
        '<td><span class="nodeFolder">Processo (ADI/1)</span></td></tr></table>'
    )
    assert parse_pecas(html, "1") == [{**dict.fromkeys(COLUNAS_PECAS), "processo": "ADI 1", "incidente": "1"}]


@pytest.mark.parametrize(("status", "local"), [(302, "erro.asp"), (202, "")])
def test_busca_sem_incidente_nem_aviso_e_pagina_inesperada(status, local):
    resposta = resposta_falsa(status=status, headers={"Location": local}, url=BUSCA_POR_NUMERO_URL)
    with pytest.raises(PaginaInesperadaError):
        incidente_da_resposta(resposta, "ADI 1")


def test_pagina_sem_a_arvore_levanta():
    with pytest.raises(PaginaInesperadaError, match="sem a árvore"):
        parse_pecas("<html><body>manutenção</body></html>", INCIDENTE)


@responses.activate
def test_desafio_do_waf_renova_o_cookie_uma_vez_e_ele_vale_para_os_pdfs(token, tmp_path):
    registrar_desafio(VISUALIZADOR_URL)
    registrar_autos()
    registrar_peca(VOLUME)
    # O cookie da busca de jurisprudência é de outro endereço e não vai junto.
    stf = jus.scraper("stf", waf_token="da-busca")

    pecas = stf.listar_pecas(INCIDENTE)
    df = stf.baixar_pecas(pecas[pecas["titulo"] == "Volume"], tmp_path)

    token.assert_called_once_with(VISUALIZADOR_URL, tribunal="STF")
    assert df["motivo_falha"].isna().all()
    assert "Cookie" not in responses.calls[0].request.headers
    for call in list(responses.calls)[1:]:
        assert call.request.headers["Cookie"] == f"{WAF_COOKIE}=token-novo"
        assert "Origin" not in call.request.headers
        assert "Referer" not in call.request.headers


@responses.activate
def test_desafio_repetido_encerra_o_lote(token):
    registrar_desafio(VISUALIZADOR_URL)

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        df = jus.scraper("stf").listar_pecas([INCIDENTE, "123"])

    assert df["motivo_falha"].tolist() == ["bloqueio_anti_bot"] * 2
    assert len(responses.calls) == 2
    token.assert_called_once()


@responses.activate
def test_403_na_busca_por_numero_encerra_o_lote_sem_insistir():
    registrar_busca("ADI", "3220", status=403)

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        df = jus.scraper("stf").listar_pecas(["ADI 3220", "ADI 1"])

    assert df["motivo_falha"].tolist() == ["bloqueio_anti_bot"] * 2
    assert len(responses.calls) == 1


@responses.activate
def test_sem_playwright_o_erro_diz_o_extra(extra_ausente):
    extra_ausente("playwright")
    registrar_desafio(VISUALIZADOR_URL)

    with pytest.raises(ExtraAusenteError, match=r"juscraper\[navegador\]"):
        jus.scraper("stf").listar_pecas(INCIDENTE)


@responses.activate
def test_retomada_da_lista_pede_so_o_que_falta(token, tmp_path):
    registrar_autos()
    registrar_desafio(VISUALIZADOR_URL)
    entradas = [INCIDENTE, "123", "456"]
    with pytest.raises(ColetaParcialError) as parcial:
        jus.scraper("stf").listar_pecas(entradas, retomada=tmp_path)
    assert len(parcial.value.resultado) >= 11

    responses.reset()
    registrar_autos("123")
    registrar_autos("456")
    df = jus.scraper("stf").listar_pecas(entradas, retomada=tmp_path)

    assert len(responses.calls) == 2
    assert df["incidente"].tolist() == [INCIDENTE] * 11 + ["123"] * 11 + ["456"] * 11
    assert list(df.columns) == COLUNAS_PECAS
    token.assert_called_once()


@responses.activate
def test_baixa_o_pdf_com_o_nome_do_incidente_e_da_peca(tmp_path):
    registrar_peca(VOLUME)
    stf = jus.scraper("stf", download_path=str(tmp_path))

    caminho = baixar_um(stf.baixar_pecas, url_peca=url_da_peca(VOLUME))

    assert Path(caminho) == tmp_path / "pecas" / f"{INCIDENTE}_{VOLUME}.pdf"
    assert Path(caminho).read_bytes() == PDF
    assert baixar_um(stf.baixar_pecas, url_peca=url_da_peca(VOLUME)) == caminho
    assert len(responses.calls) == 1


@responses.activate
def test_peca_de_acesso_restrito_nao_grava(tmp_path):
    registrar_peca(VOLUME, body=load_sample_bytes("stf", "baixar_peca/acesso_restrito.html"), content_type="text/html")

    with pytest.raises(PecaIndisponivelError, match="Documento de acesso restrito"):
        baixar_um(jus.scraper("stf").baixar_pecas, tmp_path, url_peca=url_da_peca(VOLUME))

    assert list(tmp_path.rglob("*")) == []


@responses.activate
def test_desafio_repetido_no_pdf_levanta(token, tmp_path):
    registrar_desafio(url_da_peca(VOLUME))

    with pytest.raises(WafChallengeError):
        baixar_um(jus.scraper("stf").baixar_pecas, tmp_path, url_peca=url_da_peca(VOLUME))

    token.assert_called_once()


@pytest.mark.parametrize("url", [
    None,
    float("nan"),
    "",
    "https://exemplo.com/paginadorpub/paginador.jsp?docTP=TP&docID=1&prcID=2",
    "http://redir.stf.jus.br/paginadorpub/paginador.jsp?docTP=TP&docID=1&prcID=2",
    "https://redir.stf.jus.br/paginadorpub/paginador.jsp?docTP=TP&docID=../1&prcID=2",
    "https://redir.stf.jus.br/paginadorpub/paginador.jsp?docTP=TP&docID=1",
    "https://redir.stf.jus.br/paginadorpub/paginador.jsp?docTP=TP&docID=1&docID=2",
])
def test_endereco_que_nao_e_de_peca_e_recusado_sem_pedido(url, tmp_path):
    with responses.RequestsMock() as rsps, pytest.raises(EntradaInvalidaError, match="url_peca"):
        baixar_um(jus.scraper("stf").baixar_pecas, tmp_path, url_peca=url)
    assert not rsps.calls


@responses.activate
def test_lote_baixa_as_linhas_escolhidas_e_diz_o_motivo_das_que_falham(tmp_path):
    registrar_autos()
    registrar_peca(VOLUME)
    registrar_peca(DECISAO, status=404)
    stf = jus.scraper("stf")
    pecas = stf.listar_pecas(INCIDENTE)

    with pytest.warns(UserWarning, match=r"2 download\(s\) de peça"):
        df = stf.baixar_pecas(pecas.head(3), tmp_path)

    assert list(df.columns) == [*COLUNAS_PECAS, "caminho_peca"]
    assert df["motivo_falha"].where(df["motivo_falha"].notna(), None).tolist() == ["entrada_invalida", None, "http_404"]
    assert df["caminho_peca"].dropna().tolist() == [str(tmp_path / "pecas" / f"{INCIDENTE}_{VOLUME}.pdf")]


def test_tabela_vazia_sai_vazia():
    df = jus.scraper("stf").baixar_pecas(pd.DataFrame())

    assert list(df.columns) == ["caminho_peca", "motivo_falha"]
