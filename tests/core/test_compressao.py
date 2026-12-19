"""O gancho de resposta da sessão do pacote: a compressão que o urllib3 instalado não descomprime vira erro.

Regra: ``docs/_dev/falhas.md`` > **Política HTTP por perfil** (o item do
``Accept-Encoding``). O servidor local deixa o urllib3 decidir a
descompressão, como no portal: sem o gancho, o corpo de ``Content-Encoding``
desconhecido chegaria cru, sem aviso.
"""
from __future__ import annotations

import gzip

import pytest
import requests
from urllib3.response import HTTPResponse

from juscraper.core.failures import (
    MOTIVO_COMPRESSAO_NAO_SUPORTADA,
    Destino,
    destino_da_falha,
    motivo_falha_ou_inesperada,
    repetir_resolve,
)
from juscraper.core.http import CompressaoNaoSuportadaError, HTTPScraper, nova_sessao
from tests._helpers import responder_com, servidor_local

CORPO = b'{"ok": true}'


class _Probe(HTTPScraper):
    """Subclasse mínima de HTTPScraper, com o pedido pelo ``_request_with_retry``."""

    def pedir_json(self, url: str) -> requests.Response:
        return self._request_with_retry("GET", url, expect_json=True)


@pytest.fixture
def sem_brotli(monkeypatch):
    """O urllib3 como sem o brotli e sem o zstd, também onde eles estão instalados."""
    monkeypatch.setattr(HTTPResponse, "CONTENT_DECODERS", ["gzip", "x-gzip", "deflate"])


def _resposta(content_encoding: str | None, corpo: bytes = CORPO, status: str = "200 OK", extra: str = "") -> bytes:
    cabecalho = f"Content-Encoding: {content_encoding}\r\n" if content_encoding else ""
    return (
        f"HTTP/1.1 {status}\r\n{cabecalho}{extra}Content-Length: {len(corpo)}\r\nConnection: close\r\n\r\n"
    ).encode() + corpo


def _pelo_retry(url: str) -> requests.Response:
    return _Probe().pedir_json(url)


def _direto_pela_sessao(url: str) -> requests.Response:
    """O pedido que não passa por ``_request_with_retry``, como o ``cpopg`` do eSAJ."""
    return _Probe().session.get(url, timeout=5)


PEDIDOS = pytest.mark.parametrize("pedir", [_pelo_retry, _direto_pela_sessao], ids=["retry", "sessao"])


@PEDIDOS
@pytest.mark.parametrize(
    ("content_encoding", "nao_suportadas", "como"),
    [
        ("br", ("br",), "br: pip install 'urllib3[brotli]'"),
        ("zstd", ("zstd",), "zstd: pip install -U 'urllib3[zstd]'"),
        ("gzip, BR", ("br",), "br: pip install 'urllib3[brotli]'"),
        ("compress", ("compress",), "compress: nenhum pacote do urllib3 a descomprime"),
        ("UTF-8, br", ("br",), "br: pip install 'urllib3[brotli]'"),
    ],
)
@pytest.mark.usefixtures("sem_brotli")
def test_compressao_que_o_urllib3_nao_descomprime_vira_erro_sem_nova_tentativa(
    mocker, pedir, content_encoding, nao_suportadas, como
):
    """Sem o gancho, o corpo comprimido chegaria cru: aqui, o JSON no ``expect_json`` seria retentado à toa."""
    sleep = mocker.patch("juscraper.core.http.time.sleep")
    corpo = gzip.compress(CORPO)  # bytes que não são o texto, como o corpo em br chegaria

    with servidor_local(responder_com(_resposta(content_encoding, corpo))) as servidor, pytest.raises(
        CompressaoNaoSuportadaError
    ) as erro:
        pedir(servidor.url)

    assert (erro.value.url, erro.value.content_encoding, erro.value.nao_suportadas) == (
        servidor.url, content_encoding, nao_suportadas,
    )
    assert str(erro.value) == (
        f"A resposta de {servidor.url} veio comprimida (Content-Encoding {content_encoding!r}) numa codificação "
        f"que o urllib3 instalado não descomprime; o corpo não foi lido. {como}."
    )
    assert len(servidor.pedidos) == 1
    sleep.assert_not_called()


@PEDIDOS
@pytest.mark.parametrize(
    ("content_encoding", "corpo"),
    [
        ("gzip", gzip.compress(CORPO)),
        ("GZIP", gzip.compress(CORPO)),
        ("identity", CORPO),
        (None, CORPO),
        ("UTF-8", CORPO),  # cabeçalho mal configurado, corpo sem compressão: o urllib3 o entrega como veio
        ("xpto", CORPO),
    ],
)
@pytest.mark.usefixtures("sem_brotli")
def test_compressao_que_o_urllib3_descomprime_segue(pedir, content_encoding, corpo):
    """A compressão que o urllib3 descomprime e o valor fora do registro da IANA (``_COMPRESSOES``) passam."""
    with servidor_local(responder_com(_resposta(content_encoding, corpo))) as servidor:
        resp = pedir(servidor.url)

    assert resp.json() == {"ok": True}


@pytest.mark.usefixtures("sem_brotli")
def test_resposta_cujo_corpo_nao_e_lido_nao_e_conferida():
    """O ``HEAD``, o 304 (que repete o ``Content-Encoding`` da representação) e o redirecionamento passam."""
    sessao = nova_sessao()
    with servidor_local(responder_com(_resposta("br", b""))) as servidor:
        assert sessao.head(servidor.url, timeout=5).status_code == 200
    with servidor_local(responder_com(_resposta("br", b"", status="304 Not Modified"))) as servidor:
        assert sessao.get(servidor.url, timeout=5).status_code == 304
    with servidor_local(responder_com(_resposta(None))) as destino:
        redirecionamento = _resposta("br", b"", status="302 Found", extra=f"Location: {destino.url}\r\n")
        with servidor_local(responder_com(redirecionamento)) as origem:
            resp = sessao.get(origem.url, timeout=5)
    assert resp.json() == {"ok": True}
    assert [r.status_code for r in resp.history] == [302]


@pytest.mark.usefixtures("sem_brotli")
def test_status_de_erro_fica_com_quem_trata_o_status(mocker):
    """O 404 chega a quem o lê como não encontrado; o 503 é repetido pela política, e não vira erro de compressão."""
    mocker.patch("juscraper.core.http.time.sleep")
    with servidor_local(responder_com(_resposta("br", b"x", status="404 Not Found"))) as servidor:
        assert _direto_pela_sessao(servidor.url).status_code == 404
    indisponivel = responder_com(_resposta("br", b"x", status="503 Service Unavailable"))
    with servidor_local(indisponivel, responder_com(_resposta(None))) as servidor:
        assert _pelo_retry(servidor.url).json() == {"ok": True}
    assert len(servidor.pedidos) == 2


def test_o_erro_vira_a_linha_do_proprio_motivo_e_repetir_resolve():
    """Vira linha, e a retomada pede o item de novo: depois de instalar o pacote, a chamada repetida passa."""
    erro = CompressaoNaoSuportadaError("https://portal.exemplo/consulta", "br", ("br",))

    assert motivo_falha_ou_inesperada(erro) == MOTIVO_COMPRESSAO_NAO_SUPORTADA == "compressao_nao_suportada"
    assert destino_da_falha(erro) is Destino.LINHA
    assert repetir_resolve(erro)
    assert not isinstance(erro, requests.RequestException)
