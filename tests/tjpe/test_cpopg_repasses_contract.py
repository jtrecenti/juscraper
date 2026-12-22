"""O que o ``TJPEScraper`` repassa à consulta pública do ``cpopg``: política, pasta, teto e o 403 do Akamai."""
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BloqueioAntiBotWarning
from juscraper.courts._trf.download import extract_documento_urls
from tests._helpers import AKAMAI_ACCESS_DENIED, load_sample_bytes, timeout_enviado
from tests.tjpe._cpopg_contract import BASE, CNJ, LIST_URL, _busca, _detalhe, _form

DOC_URL = BASE + "ConsultaPublica/DetalheProcessoConsultaPublica/documentoSemLoginHTML.seam"
OUTRO_CNJ = "00000021220248170001"
TERCEIRO_CNJ = "00000031220248170001"


@responses.activate
def test_politica_do_cpopg_chega_a_consulta_publica(mocker):
    """O ``timeout`` de ``politica={"cpopg": ...}`` vale nos pedidos do ``cpopg``; o do ``cjsg``, não."""
    mocker.patch("time.sleep")
    _form()
    _busca()
    _detalhe()

    jus.scraper("tjpe", sleep_time=0, politica={"cpopg": {"timeout": 7}, "cjsg": {"timeout": 5}}).cpopg(CNJ)

    assert [timeout_enviado(c.request) for c in responses.calls] == [7, 7, 7]


@responses.activate
def test_cpopg_grava_as_pecas_no_diretorio_pedido(tmp_path):
    """Com ``diretorio``, as peças vão para ele, e não para o ``download_path`` do construtor."""
    detalhe = load_sample_bytes("tjpe", "cpopg/detail_normal.html").decode("latin-1")
    ids = [d for _, d in extract_documento_urls(detalhe)]
    _form()
    _busca()
    _detalhe()
    peca = load_sample_bytes("tjpe", "cpopg/peca.html")
    for _ in ids:
        responses.add(responses.GET, DOC_URL, body=peca, content_type="text/html")
    pasta = tmp_path / "pecas"

    tjpe = jus.scraper("tjpe", sleep_time=0, download_path=str(tmp_path / "construtor"))
    df = tjpe.cpopg(CNJ, download_pecas=True, diretorio=pasta)

    assert df.iloc[0]["pecas"] == [str(pasta / CNJ / f"{d}.html") for d in ids]


@responses.activate
def test_teto_padrao_de_renovacoes_encerra_o_lote_na_segunda_sessao_expirada(mocker):
    """Com o default (2), a segunda renovação seguida que volta expirada encerra o lote: o 3º CNJ não é pedido."""
    mocker.patch("time.sleep")
    _form()
    _busca("cpopg/search_sessao_expirada.html")

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("tjpe", sleep_time=0).cpopg([CNJ, OUTRO_CNJ, TERCEIRO_CNJ])

    assert list(df["motivo_falha"]) == ["resposta_inesperada"] * 3
    assert [c.request.method for c in responses.calls] == ["GET", "POST", "GET", "POST", "POST", "GET", "POST"]


@responses.activate
def test_403_do_akamai_no_cpopg_encerra_sem_repetir_o_pedido(mocker):
    """O 403 do Akamai é bloqueio da sessão: um pedido só, e a linha sai com ``bloqueio_anti_bot``."""
    mocker.patch("time.sleep")
    responses.add(responses.GET, LIST_URL, body=AKAMAI_ACCESS_DENIED, status=403)

    with pytest.warns(BloqueioAntiBotWarning, match="bloqueio_anti_bot"):
        df = jus.scraper("tjpe", sleep_time=0).cpopg(CNJ)

    assert list(df["motivo_falha"]) == ["bloqueio_anti_bot"]
    assert len(responses.calls) == 1
