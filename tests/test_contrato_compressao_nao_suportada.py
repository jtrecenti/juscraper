"""Resposta em compressão que o urllib3 instalado não descomprime: erro com a causa, e não corpo ilegível.

Regra: ``docs/_dev/falhas.md`` > **Política HTTP por perfil** (o item do
``Accept-Encoding``). O ``responses`` entrega o corpo ao urllib3, que decide a
descompressão pelo ``Content-Encoding``, como no portal. O corpo em ``br`` é
simulado pelo sample em gzip: sem o brotli, o urllib3 o entregaria cru, e o
que importa é que ele não é o texto.

Os dois caminhos de pedido: o ``cjsg`` do TJDFT passa por
``_request_with_retry``; a busca do ``cpopg`` do eSAJ vai direto pela sessão.
"""
from __future__ import annotations

import gzip

import pytest
import responses
from responses.matchers import query_param_matcher
from urllib3.response import HTTPResponse

import juscraper as jus
from juscraper.core.http import CompressaoNaoSuportadaError
from tests._helpers import chamadas_para, load_sample_bytes, rotas_enviadas
from tests.fixtures.capture._esaj_cpopg import parametros_da_busca
from tests.fixtures.capture.tjac import CPOPG_CNJ
from tests.tjdft.test_cjsg_contract import BASE as TJDFT_URL

TJAC_BUSCA = "https://esaj.tjac.jus.br/cpopg/search.do"


@pytest.fixture(autouse=True)
def sem_brotli(monkeypatch, mocker):
    """O urllib3 como sem o brotli, também onde ele está instalado; sem as pausas entre pedidos."""
    monkeypatch.setattr(HTTPResponse, "CONTENT_DECODERS", ["gzip", "x-gzip", "deflate"])
    mocker.patch("time.sleep")


def _comprimido(sigla: str, sample: str, content_encoding: str) -> dict:
    return {"body": gzip.compress(load_sample_bytes(sigla, sample)), "headers": {"Content-Encoding": content_encoding}}


@responses.activate
def test_cjsg_pelo_retry_levanta_o_erro_da_compressao_sem_nova_tentativa():
    """Antes, o corpo cru não era JSON: três tentativas e ``InvalidJSONResponseError``, sem a causa."""
    responses.add(
        responses.POST, TJDFT_URL, content_type="application/json",
        **_comprimido("tjdft", "cjsg/results_normal_page_01.json", "br"),
    )

    with pytest.raises(CompressaoNaoSuportadaError, match=r"br: pip install 'urllib3\[brotli\]'") as erro:
        jus.scraper("tjdft").cjsg("dano moral", paginas=1)

    assert erro.value.url == TJDFT_URL
    assert len(chamadas_para(TJDFT_URL)) == 1


@responses.activate
@pytest.mark.parametrize(
    ("content_encoding", "motivo"),
    [("br", "compressao_nao_suportada"), ("gzip", None)],
)
def test_cpopg_pela_sessao_sai_com_o_motivo_da_compressao(tmp_path, content_encoding, motivo):
    """Antes, o corpo cru saía ``resposta_inesperada``; o gzip continua lido."""
    responses.add(
        responses.GET, TJAC_BUSCA, content_type="text/html;charset=UTF-8",
        match=[query_param_matcher(parametros_da_busca(CPOPG_CNJ))],
        **_comprimido("tjac", "cpopg/search.html", content_encoding),
    )

    if motivo is None:
        tabelas = jus.scraper("tjac", download_path=str(tmp_path)).cpopg(CPOPG_CNJ)
    else:
        with pytest.warns(UserWarning, match=rf"{CPOPG_CNJ}: {motivo}"):
            tabelas = jus.scraper("tjac", download_path=str(tmp_path)).cpopg(CPOPG_CNJ)

    assert tabelas["basicos"][["id_processo", "motivo_falha"]].values.tolist() == [[CPOPG_CNJ, motivo]]
    assert rotas_enviadas() == ["search.do"]
