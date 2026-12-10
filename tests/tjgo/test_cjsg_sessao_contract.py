"""Contratos da sessão autorizada pelo Turnstile que quem usa passa ao TJGO em ``jsessionid`` (issue #436).

O Projudi só busca numa sessão que passou pelo Cloudflare Turnstile; o raspador
não resolve o widget e recebe o cookie ``JSESSIONID`` dessa sessão. Na sessão
válida o portal não manda o cookie de novo; na vencida, manda um ``JSESSIONID``
novo (observado ao vivo em 10/12/2026), e o raspador para com
``SessaoTJGOExpiradaError`` em vez de devolver a busca vazia.
"""
from __future__ import annotations

import warnings

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, FalhaDeAutenticacaoError
from juscraper.core.failures import falha_propaga, repetir_resolve
from juscraper.courts.tjgo.download import AVISO_SESSAO_SEM_RESULTADOS, AVISO_TURNSTILE, SEARCH_URL
from juscraper.courts.tjgo.sessao import VARIAVEL_DE_AMBIENTE, SessaoTJGOExpiradaError
from tests._helpers import load_sample_bytes

JSESSIONID = "vlRbTmMaXEFRSykFLBFvaWrVXMo7Ep2igzjs5WIJ.cp09:server-cp09-3"
COOKIES_DA_SESSAO = f"JSESSIONID={JSESSIONID}; WIDPROP=.cp09-3"
# O ``Set-Cookie`` com que o Projudi abre outra sessão no lugar da vencida.
SESSAO_NOVA = {"Set-Cookie": "JSESSIONID=NyWR4u9JzgdFgiiqnywkF-OP65mWonMkw3iN.cp09:server-cp09-1; Path=/; Secure"}
PAGINA_1 = "cjsg/results_normal_page_01.html"
PAGINA_2 = "cjsg/results_normal_page_02.html"


def _get(headers: dict[str, str] | None = None) -> None:
    responses.get(SEARCH_URL, body=b"", status=200, headers=headers)


def _post(sample: str, headers: dict[str, str] | None = None) -> None:
    responses.post(
        SEARCH_URL,
        body=load_sample_bytes("tjgo", sample),
        status=200,
        content_type="text/html; charset=iso-8859-1",
        headers=headers,
    )


@responses.activate
def test_jsessionid_vai_com_o_widprop_em_cada_pedido(mocker):
    mocker.patch("time.sleep")
    _get()
    _post(PAGINA_1)
    _post(PAGINA_2)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = jus.scraper("tjgo", jsessionid=JSESSIONID).cjsg("dano moral", paginas=[1, 2])

    assert len(df) == 20
    assert [chamada.request.headers["Cookie"] for chamada in responses.calls] == [COOKIES_DA_SESSAO] * 3


@responses.activate
def test_jsessionid_sai_da_variavel_de_ambiente(monkeypatch):
    monkeypatch.setenv(VARIAVEL_DE_AMBIENTE, f'"{JSESSIONID}" ')
    _get()
    _post(PAGINA_1)

    jus.scraper("tjgo").cjsg("dano moral", paginas=1)

    assert responses.calls[0].request.headers["Cookie"] == COOKIES_DA_SESSAO


@pytest.mark.parametrize("valor", ["vlRbTmMaXEFRSykFLBFvaWrVXMo7Ep2igzjs5WIJ", "abc.cp09:server-", "a b:server-x"])
def test_jsessionid_sem_o_servidor_levanta_antes_da_rede(valor):
    with pytest.raises(ValueError, match="server-<id>"):
        jus.scraper("tjgo", jsessionid=valor)


@responses.activate
def test_sessao_vencida_levanta_antes_da_busca():
    _get(headers=SESSAO_NOVA)

    with pytest.raises(SessaoTJGOExpiradaError, match="venceu") as erro:
        jus.scraper("tjgo", jsessionid=JSESSIONID).cjsg("dano moral", paginas=1)

    assert "jsessionid=" in str(erro.value)
    assert [chamada.request.method for chamada in responses.calls] == ["GET"]


@responses.activate
def test_sessao_que_vence_no_meio_da_paginacao_propaga(mocker):
    """A página 2 numa sessão nova volta sem resultados: o erro diz o motivo, sem ``ColetaParcialError``."""
    mocker.patch("time.sleep")
    _get()
    _post(PAGINA_1)
    _post("cjsg/blocked_turnstile.html", headers=SESSAO_NOVA)

    with pytest.raises(SessaoTJGOExpiradaError) as erro:
        jus.scraper("tjgo", jsessionid=JSESSIONID).cjsg("dano moral", paginas=[1, 2])

    assert not isinstance(erro.value, ColetaParcialError)
    assert isinstance(erro.value, FalhaDeAutenticacaoError)
    assert falha_propaga(erro.value)
    assert not repetir_resolve(erro.value)


@responses.activate
def test_busca_vazia_na_sessao_informada_avisa_que_ela_pode_nao_estar_autorizada():
    _get()
    _post("cjsg/blocked_turnstile.html")

    with pytest.warns(UserWarning, match="sessão informada") as avisos:
        df = jus.scraper("tjgo", jsessionid=JSESSIONID).cjsg("dano moral", paginas=1)

    assert df.empty
    assert [str(aviso.message) for aviso in avisos] == [AVISO_SESSAO_SEM_RESULTADOS]


@responses.activate
def test_sem_sessao_informada_o_cookie_novo_do_portal_nao_e_conferido():
    """Sem ``jsessionid``, o portal abre a sessão no GET; a busca vazia avisa como autorizar."""
    _get(headers=SESSAO_NOVA)
    _post("cjsg/blocked_turnstile.html", headers=SESSAO_NOVA)

    with pytest.warns(UserWarning, match="Turnstile") as avisos:
        df = jus.scraper("tjgo").cjsg("dano moral", paginas=1)

    assert df.empty
    assert [str(aviso.message) for aviso in avisos] == [AVISO_TURNSTILE]
    assert "jsessionid=" in AVISO_TURNSTILE
