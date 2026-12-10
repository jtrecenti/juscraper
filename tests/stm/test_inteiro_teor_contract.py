"""Contratos offline do download de inteiro teor do STM (``baixar_inteiro_teor`` e ``baixar_inteiros_teores``).

Os dois endereços devolvem o PDF direto (sondas de 16/11 e de 06/12/2026). O
PDF em si não é sample: aos contratos basta um corpo que comece com ``%PDF-``.
"""
import re
from pathlib import Path

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError, RetryExhaustedError
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_PDF,
)
from juscraper.courts.stm.inteiro_teor import EnderecoInvalidoError, InteiroTeorIndisponivelError, url_corrigida
from tests._helpers import load_sample_bytes

PDF = b"%PDF-1.4\n%\xc7\xec\x8f\xa2\n1 0 obj\nendobj\n%%EOF\n"
UUID = "cbb3c68a2a6c472eef9576d05988cef88459cc90295cd7a818e1b04802c93d21"
# Os formatos da coluna ``url_inteiro_teor`` do cjsg.
URL_EPROC = f"https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php?acao=visualizar_acordao&uuid={UUID}"
URL_WWW2 = "https://www2.stm.jus.br/pesquisa/acordao/2015/50/10022722/10022722.pdf"
# Um dos 45 endereços que o portal publicou sem a barra entre a pasta e o arquivo (404 em 06/12/2026).
URL_SEM_BARRA = "https://www2.stm.jus.br/pesquisa/acordao/2005/510/01.000014501.0000145.pdf"
URL_COM_BARRA = "https://www2.stm.jus.br/pesquisa/acordao/2005/510/01.0000145/01.0000145.pdf"


def _arquivos(pasta: Path) -> list[Path]:
    return [arquivo for arquivo in pasta.rglob("*") if arquivo.is_file()]


def _stm(**kwargs):
    return jus.scraper("stm", sleep_time=0, **kwargs)


def _pdf(url: str) -> None:
    responses.add(responses.GET, url, body=PDF, content_type="application/pdf")


def _no_destino(pasta: Path, conteudo: bytes, nome: str = f"{UUID}.pdf") -> Path:
    """Grava ``conteudo`` em ``<pasta>/inteiro_teor/<nome>``, como um download anterior."""
    destino = pasta / "inteiro_teor" / nome
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(conteudo)
    return destino


@pytest.mark.parametrize(
    ("url", "nome"),
    [
        (URL_EPROC, f"{UUID}.pdf"),
        (URL_WWW2, "2015_50_10022722.pdf"),
        # O mesmo nome de arquivo em anos e classes diferentes: são acórdãos distintos.
        ("https://www2.stm.jus.br/pesquisa/acordao/2007/40/01.0508376/01.0508376.pdf", "2007_40_01.0508376.pdf"),
        ("https://www2.stm.jus.br/pesquisa/acordao/2008/160/01.0508376/01.0508376.pdf", "2008_160_01.0508376.pdf"),
        # Sem a pasta do documento.
        ("https://www2.stm.jus.br/pesquisa/acordao/2006/160/01.0000012.34.pdf", "2006_160_01.0000012.34.pdf"),
    ],
)
@responses.activate
def test_pdf_e_gravado_como_veio(tmp_path, url, nome):
    _pdf(url)

    caminho = _stm().baixar_inteiro_teor(url, diretorio=str(tmp_path))

    assert responses.calls[0].request.url == url
    assert Path(caminho) == tmp_path / "inteiro_teor" / nome
    assert Path(caminho).read_bytes() == PDF


@responses.activate
def test_endereco_sem_a_barra_e_pedido_com_a_barra(tmp_path):
    """O endereço publicado sem a barra dá 404; o pedido vai para o endereço com a barra."""
    responses.add(responses.GET, URL_SEM_BARRA, status=404)
    _pdf(URL_COM_BARRA)

    caminho = _stm().baixar_inteiro_teor(URL_SEM_BARRA, diretorio=str(tmp_path))

    assert [call.request.url for call in responses.calls] == [URL_COM_BARRA]
    assert Path(caminho) == tmp_path / "inteiro_teor" / "2005_510_01.0000145.pdf"


@pytest.mark.parametrize(
    "url",
    [
        URL_EPROC,
        URL_WWW2,
        URL_COM_BARRA,
        # Pasta e arquivo de nomes diferentes não são a pasta colada ao arquivo.
        "https://www2.stm.jus.br/pesquisa/acordao/2005/510/01.000014501.0000146.pdf",
    ],
)
def test_url_corrigida_so_mexe_na_pasta_colada_ao_arquivo_de_mesmo_nome(url):
    assert url_corrigida(url) == url


@responses.activate
def test_sem_diretorio_grava_no_download_path(tmp_path):
    _pdf(URL_WWW2)

    caminho = _stm(download_path=str(tmp_path)).baixar_inteiro_teor(URL_WWW2)

    assert Path(caminho) == tmp_path / "inteiro_teor" / "2015_50_10022722.pdf"


@pytest.mark.parametrize(
    "url",
    [
        None,
        float("nan"),
        "",
        "http://www2.stm.jus.br/pesquisa/acordao/2015/50/10022722/10022722.pdf",
        "https://www2.stm.jus.br/pesquisa/acordao/2015/50/10022722/",
        "https://www2.stm.jus.br/outra/pasta/10022722.pdf",
        "https://www2.stm.jus.br/pesquisa/acordao/2015/50/../10022722.pdf",
        "https://www2.stm.jus.br/pesquisa/acordao/2015/50/10022722/10022722.pdf?x=1",
        "https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php?acao=outra&uuid=abc123",
        "https://eproc2g.stm.jus.br/outro.php?acao=visualizar_acordao&uuid=abc123",
        "https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php?acao=visualizar_acordao",
        "https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php?acao=visualizar_acordao&uuid=../x",
        "https://exemplo.com/pesquisa/acordao/2015/50/10022722/10022722.pdf",
    ],
)
@responses.activate
def test_endereco_fora_do_formato_levanta_antes_do_pedido(tmp_path, url):
    with pytest.raises(EnderecoInvalidoError, match="url_inteiro_teor"):
        _stm().baixar_inteiro_teor(url, diretorio=str(tmp_path))

    assert len(responses.calls) == 0


def test_endereco_invalido_e_value_error():
    assert issubclass(EnderecoInvalidoError, ValueError)


@pytest.mark.parametrize(
    "corpo",
    ["<html>Acórdão não encontrado</html>".encode(), b"", b"%PD", b"PDF-1.4 sem o sinal do formato"],
)
@responses.activate
def test_resposta_sem_pdf_levanta_e_nao_grava(tmp_path, corpo):
    responses.add(responses.GET, URL_EPROC, body=corpo, content_type="text/html")

    with pytest.raises(InteiroTeorIndisponivelError, match="sem PDF") as erro:
        _stm().baixar_inteiro_teor(URL_EPROC, diretorio=str(tmp_path))

    assert erro.value.url == URL_EPROC
    assert _arquivos(tmp_path) == []


@responses.activate
def test_erro_http_levanta_e_nao_grava(tmp_path):
    responses.add(responses.GET, URL_WWW2, status=404)

    with pytest.raises(requests.HTTPError, match="404"):
        _stm().baixar_inteiro_teor(URL_WWW2, diretorio=str(tmp_path))

    assert _arquivos(tmp_path) == []


@responses.activate
def test_status_passageiro_esgotado_sobe_o_erro_das_tentativas(mocker, tmp_path):
    """503 persistente é falha do serviço, não do documento: sobe o erro das tentativas esgotadas."""
    mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL_WWW2, status=503)

    with pytest.raises(RetryExhaustedError):
        _stm().baixar_inteiro_teor(URL_WWW2, diretorio=str(tmp_path))

    assert _arquivos(tmp_path) == []


def _waf(url: str) -> None:
    responses.add(
        responses.GET, url, body=load_sample_bytes("stm", "cjsg/waf_rejected.html"), content_type="text/html"
    )


@responses.activate
def test_bloqueio_do_waf_levanta_e_nao_grava(tmp_path):
    """Em 16/11/2026, ``www2`` devolveu a um IP de datacenter a mesma página do WAF do portal."""
    _waf(URL_WWW2)

    with pytest.raises(BotChallengeBlockedError, match="Request Rejected"):
        _stm().baixar_inteiro_teor(URL_WWW2, diretorio=str(tmp_path))

    assert _arquivos(tmp_path) == []


def _cjsg(*urls: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(urls))], "url_inteiro_teor": list(urls)})


@responses.activate
def test_lote_uma_linha_por_acordao_com_o_motivo_da_falha(tmp_path):
    """A célula vazia sai ``entrada_invalida`` sem pedido; a resposta sem PDF, ``nao_pdf``; o 404, ``http_404``."""
    _pdf(URL_EPROC)
    _pdf(URL_COM_BARRA)
    responses.add(responses.GET, URL_WWW2, body=b"<html>erro</html>", content_type="text/html")
    sem_arquivo = "https://www2.stm.jus.br/pesquisa/acordao/2005/510/09.9999999/09.9999999.pdf"
    responses.add(responses.GET, sem_arquivo, status=404)

    with pytest.warns(UserWarning, match="3 download"):
        df = _stm().baixar_inteiros_teores(
            _cjsg(URL_EPROC, None, URL_SEM_BARRA, URL_WWW2, sem_arquivo), diretorio=str(tmp_path)
        )

    assert list(df.columns) == ["processo", "url_inteiro_teor", "caminho_inteiro_teor", "motivo_falha"]
    assert list(df["motivo_falha"]) == [None, MOTIVO_ENTRADA_INVALIDA, None, MOTIVO_NAO_PDF, "http_404"]
    assert df.loc[0, "caminho_inteiro_teor"] == str(tmp_path / "inteiro_teor" / f"{UUID}.pdf")
    assert df.loc[2, "caminho_inteiro_teor"] == str(tmp_path / "inteiro_teor" / "2005_510_01.0000145.pdf")
    assert df.loc[[1, 3, 4], "caminho_inteiro_teor"].isna().all()
    assert len(responses.calls) == 4


@responses.activate
def test_aviso_da_linha_sem_processo_cita_o_endereco(tmp_path):
    """A célula ``processo`` vazia (``NaN``) não vira ``nan`` no aviso: a linha é citada pelo endereço."""
    responses.add(responses.GET, URL_WWW2, status=404)
    cjsg = pd.DataFrame({"processo": [float("nan")], "url_inteiro_teor": [URL_WWW2]})

    with pytest.warns(UserWarning, match=f"{re.escape(URL_WWW2)}: http_404"):
        _stm().baixar_inteiros_teores(cjsg, diretorio=str(tmp_path))


@responses.activate
def test_lote_le_a_tabela_de_csv_com_celulas_vazias(tmp_path):
    """As células vazias voltam de CSV como ``NaN``: a linha é citada pela coluna preenchida, sem "nan"."""
    responses.add(responses.GET, URL_WWW2, status=404)
    arquivo = tmp_path / "cjsg.csv"
    pd.DataFrame({"processo": [None, None], "url_inteiro_teor": [URL_WWW2, None]}).to_csv(arquivo, index=False)

    with pytest.warns(UserWarning, match=r"2 download") as avisos:
        df = _stm().baixar_inteiros_teores(pd.read_csv(arquivo), diretorio=str(tmp_path))

    mensagem = str(avisos[0].message)
    assert f"{URL_WWW2}: http_404" in mensagem
    assert f"(sem processo nem url_inteiro_teor): {MOTIVO_ENTRADA_INVALIDA}" in mensagem
    assert "nan" not in mensagem
    assert list(df["motivo_falha"]) == ["http_404", MOTIVO_ENTRADA_INVALIDA]


@responses.activate
def test_lote_espera_sleep_time_entre_os_pedidos(mocker, tmp_path):
    sleep = mocker.patch("juscraper.core.intervalo.time.sleep")
    _pdf(URL_EPROC)
    _pdf(URL_WWW2)

    jus.scraper("stm", sleep_time=3).baixar_inteiros_teores(_cjsg(URL_EPROC, URL_WWW2), diretorio=str(tmp_path))

    assert len(sleep.call_args_list) == 1
    assert 0 < sleep.call_args.args[0] <= 3


@responses.activate
def test_lote_bloqueio_do_waf_encerra_o_lote(tmp_path):
    _pdf(URL_EPROC)
    _waf(URL_WWW2)

    with pytest.warns(UserWarning, match=MOTIVO_BLOQUEIO_ANTI_BOT):
        df = _stm().baixar_inteiros_teores(_cjsg(URL_EPROC, URL_WWW2, URL_COM_BARRA), diretorio=str(tmp_path))

    assert list(df["motivo_falha"]) == [None, MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_BLOQUEIO_ANTI_BOT]
    assert [call.request.url for call in responses.calls] == [URL_EPROC, URL_WWW2]


@responses.activate
def test_lote_com_retomada_baixa_so_o_que_falta(tmp_path):
    """O bloqueio grava a linha baixada; a retomada pede só a bloqueada e a seguinte."""
    pasta = tmp_path / "retomada"
    cjsg = _cjsg(URL_EPROC, URL_WWW2, URL_COM_BARRA)
    _pdf(URL_EPROC)
    _waf(URL_WWW2)
    with pytest.raises(ColetaParcialError):
        _stm().baixar_inteiros_teores(cjsg, diretorio=str(tmp_path), retomada=pasta)

    responses.reset()
    _pdf(URL_WWW2)
    _pdf(URL_COM_BARRA)
    df = _stm().baixar_inteiros_teores(cjsg, diretorio=str(tmp_path), retomada=pasta)

    assert [call.request.url for call in responses.calls] == [URL_WWW2, URL_COM_BARRA]
    assert df["motivo_falha"].isna().all()
    assert df["caminho_inteiro_teor"].notna().all()


@responses.activate
def test_pdf_ja_baixado_volta_sem_pedido(tmp_path):
    """O destino que já começa com ``%PDF-`` não é baixado de novo; o caminho volta como se tivesse baixado."""
    destino = _no_destino(tmp_path, PDF)

    caminho = _stm().baixar_inteiro_teor(URL_EPROC, diretorio=str(tmp_path))

    assert Path(caminho) == destino
    assert len(responses.calls) == 0
    assert destino.read_bytes() == PDF


@pytest.mark.parametrize("quebrado", [b"", b"%PD", b"<html>erro</html>"], ids=["vazio", "truncado", "html"])
@responses.activate
def test_arquivo_vazio_ou_quebrado_e_baixado_de_novo(tmp_path, quebrado):
    _no_destino(tmp_path, quebrado)
    _pdf(URL_EPROC)

    caminho = _stm().baixar_inteiro_teor(URL_EPROC, diretorio=str(tmp_path))

    assert len(responses.calls) == 1
    assert Path(caminho).read_bytes() == PDF


@responses.activate
def test_lote_pede_so_os_pdfs_que_faltam_na_pasta(tmp_path):
    """Sem ``retomada``, o PDF que já está em ``diretorio`` sai com o caminho e sem pedido."""
    _no_destino(tmp_path, PDF)
    _pdf(URL_WWW2)

    df = _stm().baixar_inteiros_teores(_cjsg(URL_EPROC, URL_WWW2), diretorio=str(tmp_path))

    assert [call.request.url for call in responses.calls] == [URL_WWW2]
    assert df["motivo_falha"].isna().all()
    assert list(df["caminho_inteiro_teor"]) == [
        str(tmp_path / "inteiro_teor" / f"{UUID}.pdf"),
        str(tmp_path / "inteiro_teor" / "2015_50_10022722.pdf"),
    ]


@responses.activate
def test_lote_aceita_diretorio_path_com_retomada(tmp_path):
    _pdf(URL_EPROC)

    df = _stm().baixar_inteiros_teores(_cjsg(URL_EPROC), tmp_path / "destino", retomada=tmp_path / "pasta")

    assert df["caminho_inteiro_teor"].tolist() == [str(tmp_path / "destino" / "inteiro_teor" / f"{UUID}.pdf")]
