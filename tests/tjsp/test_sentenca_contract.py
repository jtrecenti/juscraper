"""Contratos offline de ``TJSPScraper.baixar_sentenca`` e ``baixar_sentencas``.

As linhas vêm do parser do cjpg sobre a captura real
``samples/cjpg/results_normal_page_01.html``. ``cjpg/obterArquivo.do``
redireciona (302) para a pasta gravada em
``samples/documentos/pasta_167379827.html``, e ``getPDF.do`` sai com os
``parametros`` dela.
"""

import json
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.exceptions import BloqueioAntiBotWarning, BotChallengeBlockedError
from juscraper.courts._esaj.acordao import EntradaInvalidaError
from juscraper.courts._esaj.cjpg_parse import _codigos_inteiro_teor, cjpg_parse_single
from juscraper.courts._esaj.pasta import DocumentoNaoPdfError, parse_parametros_pasta
from tests._helpers import PDF_FALSO, chamadas_para, load_sample, load_sample_bytes, url_enviada

ESAJ = "https://esaj.tjsp.jus.br"
CD_PROCESSO, CD_FORO, CD_DOCUMENTO = "3I0006RUY0000", "126", "167379827"
_PASTA = json.loads(load_sample("tjsp", "documentos/redirecionamentos.json"))[f"sentenca_{CD_DOCUMENTO}"]


def _cjpg():
    """A tabela como ``cjpg()`` a devolve: o embrulho público troca o ausente por ``None``."""
    return _texto_ausente_como_none(
        cjpg_parse_single(Path(__file__).parent / "samples" / "cjpg" / "results_normal_page_01.html")
    )


def _registrar_sentenca(cd_documento=CD_DOCUMENTO, pdf=PDF_FALSO):
    responses.add(
        responses.GET,
        f"{ESAJ}/cjpg/obterArquivo.do",
        status=302,
        headers={"Location": _PASTA},
        match=[query_param_matcher({"cdDocumento": cd_documento}, strict_match=False)],
    )
    responses.add(
        responses.GET,
        _PASTA.split("?")[0],
        body=load_sample_bytes("tjsp", f"documentos/pasta_{CD_DOCUMENTO}.html"),
        content_type="text/html;charset=UTF-8",
        match=[query_param_matcher(dict(parse_qsl(urlsplit(_PASTA).query, keep_blank_values=True)))],
    )
    parametros = parse_parametros_pasta(load_sample("tjsp", f"documentos/pasta_{CD_DOCUMENTO}.html"))
    responses.add(
        responses.GET,
        f"{ESAJ}/pastadigital/getPDF.do",
        body=pdf,
        match=[query_param_matcher(dict(parse_qsl(parametros, keep_blank_values=True)))],
    )


def test_cjpg_traz_os_quatro_codigos_do_inteiro_teor():
    linha = _cjpg().iloc[0]

    assert (linha.cd_processo, linha.cd_foro, linha.nm_alias, linha.cd_documento) == (
        CD_PROCESSO,
        CD_FORO,
        None,
        CD_DOCUMENTO,
    )


@pytest.mark.parametrize(
    ("nome", "esperado"),
    [
        ("A1-2-PG5-3", ("A1", "2", "PG5", "3")),
        ("A1-2--3", ("A1", "2", None, "3")),
        ("A1-2", ("A1", None, None, None)),
        (None, (None, None, None, None)),
        ("", (None, None, None, None)),
    ],
)
def test_codigos_inteiro_teor(nome, esperado):
    codigos = _codigos_inteiro_teor(nome)

    assert tuple(codigos.values()) == esperado
    assert list(codigos) == ["cd_processo", "cd_foro", "nm_alias", "cd_documento"]


@responses.activate
def test_baixar_sentenca_pede_obter_arquivo_com_os_quatro_codigos(tmp_path, mocker):
    mocker.patch("time.sleep")
    _registrar_sentenca()
    linha = _cjpg().iloc[0]

    caminho = jus.scraper("tjsp", download_path=str(tmp_path / "padrao")).baixar_sentenca(
        linha.cd_processo, linha.cd_foro, linha.cd_documento, linha.nm_alias, diretorio=str(tmp_path / "destino")
    )

    assert caminho == str(tmp_path / "destino" / "sentencas" / f"{CD_PROCESSO}_{CD_DOCUMENTO}.pdf")
    assert Path(caminho).read_bytes() == PDF_FALSO
    (pedido,) = chamadas_para("obterArquivo.do")
    assert dict(parse_qsl(urlsplit(url_enviada(pedido)).query, keep_blank_values=True)) == {
        "cdProcesso": CD_PROCESSO,
        "cdForo": CD_FORO,
        "nmAlias": "",
        "cdDocumento": CD_DOCUMENTO,
    }
    assert len(chamadas_para("getPDF.do")) == 1
    assert "Chrome/" in pedido.headers["User-Agent"]
    assert not (tmp_path / "padrao").exists()


@responses.activate
def test_baixar_sentenca_usa_download_path_sem_diretorio(tmp_path, mocker):
    mocker.patch("time.sleep")
    _registrar_sentenca()

    caminho = jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentenca(CD_PROCESSO, CD_FORO, CD_DOCUMENTO)

    assert caminho == str(tmp_path / "sentencas" / f"{CD_PROCESSO}_{CD_DOCUMENTO}.pdf")


@responses.activate
def test_baixar_sentenca_espaca_os_pedidos(tmp_path, mocker):
    """Os dois pedidos da sentença respeitam ``sleep_time``, como os do acórdão."""
    sleep = mocker.patch("juscraper.core.intervalo.time.sleep")
    _registrar_sentenca()
    scraper = jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=3)

    scraper.baixar_sentenca(CD_PROCESSO, CD_FORO, CD_DOCUMENTO)

    assert sleep.call_count == 1
    assert 0 < sleep.call_args.args[0] <= 3


@responses.activate
def test_baixar_sentenca_recusa_corpo_sem_pdf(tmp_path, mocker):
    mocker.patch("time.sleep")
    _registrar_sentenca(pdf=b"<html>erro</html>")

    with pytest.raises(DocumentoNaoPdfError):
        jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentenca(CD_PROCESSO, CD_FORO, CD_DOCUMENTO)

    assert not list(tmp_path.rglob("*.pdf"))


@pytest.mark.parametrize(
    ("campo", "valores"),
    [
        ("cd_processo", ("../x", CD_FORO, CD_DOCUMENTO, None)),
        ("cd_foro", (CD_PROCESSO, "12a", CD_DOCUMENTO, None)),
        ("cd_documento", (CD_PROCESSO, CD_FORO, "", None)),
        ("cd_documento", (CD_PROCESSO, CD_FORO, float("nan"), None)),
        ("nm_alias", (CD_PROCESSO, CD_FORO, CD_DOCUMENTO, "PG5&x=1")),
        # O ``bool`` não é código, ainda que ``"True"`` caiba no formato do alias.
        ("nm_alias", (CD_PROCESSO, CD_FORO, CD_DOCUMENTO, True)),
    ],
)
@responses.activate
def test_baixar_sentenca_recusa_codigo_fora_do_formato_sem_pedido(tmp_path, campo, valores):
    with pytest.raises(EntradaInvalidaError, match=f"{campo} inválido"):
        jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentenca(*valores)

    assert len(responses.calls) == 0


@responses.activate
def test_baixar_sentencas_por_linha_com_falhas_num_aviso(tmp_path, mocker):
    mocker.patch("time.sleep")
    _registrar_sentenca()
    cjpg = _cjpg().head(3).copy()
    # Linha 2: a pasta não abre. Linha 3: código adulterado, sem pedido.
    responses.add(
        responses.GET,
        f"{ESAJ}/cjpg/obterArquivo.do",
        body="<html>sem pasta</html>",
        match=[query_param_matcher({"cdDocumento": cjpg.iloc[1].cd_documento}, strict_match=False)],
    )
    cjpg.loc[cjpg.index[2], "cd_foro"] = "x"

    with pytest.warns(UserWarning, match="download\\(s\\) de sentença") as avisos:
        resultado = jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentencas(cjpg)

    assert list(resultado.columns) == [*cjpg.columns, "caminho_sentenca", "motivo_falha"]
    assert resultado["caminho_sentenca"].tolist() == [
        str(tmp_path / "sentencas" / f"{CD_PROCESSO}_{CD_DOCUMENTO}.pdf"),
        None,
        None,
    ]
    assert resultado["motivo_falha"].tolist() == [None, "resposta_inesperada", "entrada_invalida"]
    assert len(chamadas_para("obterArquivo.do")) == 2
    mensagem = str(avisos[0].message)
    assert f"{cjpg.iloc[1].cd_processo}/{cjpg.iloc[1].cd_documento}: resposta_inesperada" in mensagem
    pd.testing.assert_frame_equal(resultado[cjpg.columns], cjpg)


@responses.activate
def test_baixar_sentencas_erro_de_rede_vira_motivo(tmp_path, mocker):
    mocker.patch("time.sleep")
    cjpg = _cjpg().head(1)
    responses.add(responses.GET, f"{ESAJ}/cjpg/obterArquivo.do", status=404)

    with pytest.warns(UserWarning, match="http_404"):
        resultado = jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentencas(cjpg)

    assert resultado["motivo_falha"].tolist() == ["http_404"]


@responses.activate
def test_baixar_sentencas_desafio_anti_bot_encerra_o_lote_sem_perder_as_linhas(tmp_path, mocker):
    """Bloqueio na linha 2 de 3: a linha 1 fica (#471), e a 3 sai ``bloqueio_anti_bot`` sem pedido."""
    mocker.patch("time.sleep")
    # Documentos diferentes: o PDF já gravado de um documento repetido não seria pedido de novo.
    cjpg = pd.concat([_cjpg().head(1)] * 3, ignore_index=True).assign(cd_documento=[CD_DOCUMENTO, "2", "3"])
    _registrar_sentenca()
    responses.add(
        responses.GET, f"{ESAJ}/cjpg/obterArquivo.do", body=BotChallengeBlockedError("TJSP", f"{ESAJ}/cjpg")
    )

    with pytest.warns(BloqueioAntiBotWarning, match="2 download\\(s\\) de sentença falharam.*bloqueio_anti_bot"):
        resultado = jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentencas(cjpg)

    assert resultado["caminho_sentenca"].isna().tolist() == [False, True, True]
    assert resultado["motivo_falha"].tolist() == [None, "bloqueio_anti_bot", "bloqueio_anti_bot"]
    assert len(chamadas_para("obterArquivo.do")) == 2


@responses.activate
def test_baixar_sentenca_aceita_codigo_float_inteiro_de_csv(tmp_path, mocker):
    """A coluna numérica volta de CSV como ``float`` quando tem célula vazia."""
    mocker.patch("time.sleep")
    _registrar_sentenca()

    caminho = jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentenca(
        CD_PROCESSO, float(CD_FORO), float(CD_DOCUMENTO)
    )

    assert caminho == str(tmp_path / "sentencas" / f"{CD_PROCESSO}_{CD_DOCUMENTO}.pdf")
    assert parse_qsl(urlsplit(url_enviada(chamadas_para("obterArquivo.do")[0])).query)[1] == ("cdForo", CD_FORO)


def test_baixar_sentencas_exige_as_colunas_dos_codigos(tmp_path):
    cjpg = _cjpg().drop(columns=["cd_foro", "nm_alias"])

    with pytest.raises(ValueError, match="cd_foro"):
        jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentencas(cjpg)


@responses.activate
def test_aviso_da_linha_sem_cd_processo_nao_diz_nan(tmp_path, mocker):
    mocker.patch("time.sleep")
    cjpg = _cjpg().head(1).assign(cd_processo=float("nan"))

    with pytest.warns(UserWarning, match=f"Falhas: \\(sem cd_processo\\)/{CD_DOCUMENTO}: entrada_invalida"):
        jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentencas(cjpg)


@responses.activate
def test_sentenca_ja_baixada_volta_sem_pedido(tmp_path, mocker):
    mocker.patch("time.sleep")
    destino = tmp_path / "sentencas" / f"{CD_PROCESSO}_{CD_DOCUMENTO}.pdf"
    destino.parent.mkdir()
    destino.write_bytes(PDF_FALSO)

    caminho = jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentenca(CD_PROCESSO, CD_FORO, CD_DOCUMENTO)

    assert caminho == str(destino)
    assert not responses.calls


@pytest.mark.parametrize("quebrado", [b"", b"<html>erro</html>"], ids=["vazio", "html"])
@responses.activate
def test_sentenca_vazia_ou_html_no_destino_e_baixada_de_novo(tmp_path, mocker, quebrado):
    mocker.patch("time.sleep")
    _registrar_sentenca()
    destino = tmp_path / "sentencas" / f"{CD_PROCESSO}_{CD_DOCUMENTO}.pdf"
    destino.parent.mkdir()
    destino.write_bytes(quebrado)

    jus.scraper("tjsp", download_path=str(tmp_path)).baixar_sentenca(CD_PROCESSO, CD_FORO, CD_DOCUMENTO)

    assert len(chamadas_para("getPDF.do")) == 1
    assert destino.read_bytes() == PDF_FALSO


@responses.activate
def test_baixar_sentencas_aceita_diretorio_path_com_retomada(tmp_path, mocker):
    mocker.patch("time.sleep")
    _registrar_sentenca()

    resultado = jus.scraper("tjsp").baixar_sentencas(_cjpg().head(1), tmp_path / "destino", retomada=tmp_path / "pasta")

    assert resultado["caminho_sentenca"].tolist() == [
        str(tmp_path / "destino" / "sentencas" / f"{CD_PROCESSO}_{CD_DOCUMENTO}.pdf")
    ]
