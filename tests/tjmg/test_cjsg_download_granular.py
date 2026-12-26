"""Testes granulares para ``juscraper.courts.tjmg.download``.

Cobrem os helpers privados do modulo (``_build_params``,
``_extract_total``, ``_fetch_page``, ``resolver_captcha``, ``jsessionid``) isoladamente.
A intencao e detectar drift de assinatura/comportamento mesmo sem
promove-los a publicos: testes podem importar privados com ``_`` e o
projeto ja segue esse padrao (ver ``tests/jusbr/test_download_granular.py``
e ``tests/trf1/test_cpopg_contract.py``).

O caminho feliz de ``resolver_captcha`` (PNG -> decrypt -> DWR) ja e
exercido em ``test_cjsg_contract.py``; aqui cobrimos os casos de borda:
``txtcaptcha`` ausente (``TxtcaptchaAusenteError``, issue #159) e leitura
vazia.
"""
from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
import requests
import responses

from juscraper.core.exceptions import CaptchaEsgotadoError, TxtcaptchaAusenteError
from juscraper.core.failures import MOTIVO_CAPTCHA_ESGOTADO, motivo_falha_ou_inesperada
from juscraper.courts.tjmg.captcha import exigir_captcha, resolver_captcha
from juscraper.courts.tjmg.download import (
    CAPTCHA_CJSG,
    SEARCH_URL,
    _build_params,
    _extract_total,
    _fetch_page,
    fetch_page_revalidating,
    jsessionid,
)
from juscraper.courts.tjmg.schemas import InputCJSGTJMG
from tests._helpers import load_sample_bytes, query_param_subset_matcher, resposta_falsa


def _build_params_defaults(pagina: int = 1, total: int = 1, **filtros: Any) -> dict:
    """``_build_params`` com ``pesquisa="termo"`` e os defaults do input; cada teste sobrescreve o que importa."""
    return _build_params(InputCJSGTJMG(**{"pesquisa": "termo", **filtros}), pagina, total)


# ---------------------------------------------------------------------------
# _build_params
# ---------------------------------------------------------------------------


class TestBuildParams:
    """``_build_params`` e funcao pura; testamos cada propagacao isoladamente."""

    def test_offset_pagina_1_linhas_10(self):
        params = _build_params_defaults(pagina=1, tamanho_pagina=10)
        assert params["numeroRegistro"] == "1"

    def test_offset_pagina_2_linhas_10(self):
        params = _build_params_defaults(pagina=2, tamanho_pagina=10)
        assert params["numeroRegistro"] == "11"

    def test_offset_pagina_3_linhas_50(self):
        params = _build_params_defaults(pagina=3, tamanho_pagina=50)
        assert params["numeroRegistro"] == "101"

    def test_pesquisa_propaga_para_palavras(self):
        params = _build_params_defaults(pesquisa="dano moral")
        assert params["palavras"] == "dano moral"

    def test_pesquisar_por_propaga(self):
        params = _build_params_defaults(pesquisar_por="acordao")
        assert params["pesquisarPor"] == "acordao"

    def test_order_by_propaga(self):
        params = _build_params_defaults(order_by="0")
        assert params["orderByData"] == "0"

    def test_total_e_pagina_propagam(self):
        params = _build_params_defaults(total=42, pagina=3)
        assert params["totalLinhas"] == "42"
        assert params["paginaNumero"] == "3"

    def test_datas_julgamento_propagam(self):
        params = _build_params_defaults(
            data_julgamento_inicio="01/01/2025",
            data_julgamento_fim="31/01/2025",
        )
        assert params["dataJulgamentoInicial"] == "01/01/2025"
        assert params["dataJulgamentoFinal"] == "31/01/2025"

    def test_datas_publicacao_propagam(self):
        params = _build_params_defaults(
            data_publicacao_inicio="01/02/2025",
            data_publicacao_fim="28/02/2025",
        )
        assert params["dataPublicacaoInicial"] == "01/02/2025"
        assert params["dataPublicacaoFinal"] == "28/02/2025"

    def test_datas_vazias_viram_strings_vazias(self):
        # Backend TJMG nao aceita ausencia das chaves; precisa "" literal.
        params = _build_params_defaults()
        for key in (
            "dataJulgamentoInicial",
            "dataJulgamentoFinal",
            "dataPublicacaoInicial",
            "dataPublicacaoFinal",
        ):
            assert params[key] == ""

    def test_linhas_por_pagina_propaga(self):
        params = _build_params_defaults(tamanho_pagina=20)
        assert params["linhasPorPagina"] == "20"

    def test_chaves_estaticas_presentes(self):
        # Backend reclama se o form vier "limpo"; estes campos sao
        # decorativos mas obrigatorios na pratica. Guard contra remocao.
        params = _build_params_defaults()
        assert params["pesquisaPalavras"] == "Pesquisar"
        assert "Clique na lupa" in params["referenciaLegislativa"]


# ---------------------------------------------------------------------------
# _extract_total
# ---------------------------------------------------------------------------


class TestExtractTotal:
    """``_extract_total`` casca os dois padroes em ordem fixa.

    Cascata: o aviso ``muitos resultados (N)`` primeiro, ``totalLinhas=N`` depois.
    Em ``cjsg_download`` o caller curto-circuita antes quando o aviso
    aparece, mas o contrato do helper isolado contempla ambos os ramos.
    """

    @staticmethod
    def _aviso(n: str) -> str:
        return f'<p class="aviso">\n\t\n\t\tSua pesquisa encontrou muitos resultados ({n}) e não pode ser exibida.'

    def test_total_linhas_pattern(self):
        assert _extract_total("<html>totalLinhas=42</html>") == 42

    def test_total_linhas_em_url(self):
        html = '<a href="search?numeroRegistro=1&totalLinhas=123&x=1">'
        assert _extract_total(html) == 123

    def test_muitos_resultados_com_ponto(self):
        # ``.replace(".", "")`` em ``_extract_total`` trata separador de milhar.
        assert _extract_total(self._aviso("1.234")) == 1234

    def test_muitos_resultados_com_virgula(self):
        # ``.replace(",", "")`` cobre locale alternativo; guard contra
        # remocao acidental do segundo replace em ``_extract_total``.
        assert _extract_total(self._aviso("2,500")) == 2500

    def test_muitos_resultados_simples(self):
        assert _extract_total(self._aviso("50")) == 50

    def test_muitos_resultados_precede_total_linhas(self):
        # Cascata: o aviso primeiro. Caso patologico que documenta a ordem.
        assert _extract_total(f"{self._aviso('5')} ... totalLinhas=99") == 5

    def test_muitos_resultados_com_outro_texto_antes_no_aviso(self):
        assert _extract_total('<p class="aviso">A busca retornou muitos resultados (7.001).') == 7001

    def test_muitos_resultados_fora_do_aviso_nao_conta(self):
        # A frase numa ementa da lista não é a recusa: vale o ``totalLinhas``.
        html = "<strong>Ementa:</strong> Sua pesquisa encontrou muitos resultados (5) ... totalLinhas=99"
        assert _extract_total(html) == 99

    def test_returns_none_when_no_pattern(self):
        assert _extract_total("<html><body>nada aqui</body></html>") is None


# ---------------------------------------------------------------------------
# _fetch_page
# ---------------------------------------------------------------------------


def _session_request_fn(session: requests.Session):
    """``RequestFn`` minimo que delega ao ``session.request`` (mockavel por ``responses``).

    Em uso real o ``request_fn`` e ``TJMGScraper._request_with_retry``, que
    centraliza retry + ``raise_for_status``. ``_fetch_page`` depende so do
    contrato ``(method, url, **kw) -> Response`` — esse wrapper o satisfaz
    sem amarrar o teste ao stack de retry; o ``perfil=`` e descartado.
    """
    def request_fn(method, url, *, perfil=None, **kwargs):  # noqa: ARG001 - recebe o perfil= por nome e o descarta
        return session.request(method, url, **kwargs)
    return request_fn


class TestFetchPage:
    """``_fetch_page`` chama ``request_fn("GET", SEARCH_URL, ...)`` e forca encoding latin-1."""

    @responses.activate
    def test_get_em_search_url_com_params(self):
        responses.add(
            responses.GET,
            SEARCH_URL,
            body=b"<html>ok</html>",
            status=200,
            content_type="text/html; charset=ISO-8859-1",
            match=[query_param_subset_matcher({
                "numeroRegistro": "1",
                "palavras": "dano moral",
            })],
        )
        request_fn = _session_request_fn(requests.Session())
        result = _fetch_page(
            request_fn,
            {"numeroRegistro": "1", "palavras": "dano moral"},
        )
        assert result == "<html>ok</html>"
        assert len(responses.calls) == 1

    @responses.activate
    def test_force_encoding_iso_8859_1(self):
        # Body em latin-1; servidor anuncia utf-8 (mentira proposital).
        # ``_fetch_page`` sobrescreve ``resp.encoding`` para iso-8859-1,
        # entao o texto sai certo apesar do header errado.
        body = "AÇÃO".encode("iso-8859-1")
        responses.add(
            responses.GET,
            SEARCH_URL,
            body=body,
            status=200,
            content_type="text/html; charset=utf-8",
        )
        request_fn = _session_request_fn(requests.Session())
        result = _fetch_page(request_fn, {"palavras": "x"})
        assert result == "AÇÃO"

    def test_invoca_request_fn_com_get_e_search_url(self):
        # Contrato minimo: GET + url + params + perfil "cjsg", que traz o
        # timeout e o retry de rede (o timeout e pinado em
        # ``test_cjsg_contract.py::test_cjsg_timeout_vem_do_perfil``).
        response = MagicMock()
        response.text = "<html>ok</html>"
        request_fn = MagicMock(return_value=response)

        result = _fetch_page(request_fn, {"palavras": "x"})

        assert result == "<html>ok</html>"
        request_fn.assert_called_once()
        method, url = request_fn.call_args.args
        assert method == "GET"
        assert url == SEARCH_URL
        assert request_fn.call_args.kwargs["params"] == {"palavras": b"x"}
        assert request_fn.call_args.kwargs["perfil"] == "cjsg"


# ---------------------------------------------------------------------------
# resolver_captcha e jsessionid
# ---------------------------------------------------------------------------


class TestSolveCaptcha:
    """Caso de borda do lazy import: ``txtcaptcha`` ausente.

    O caminho feliz ja e coberto pelos contratos de ``cjsg`` em
    ``test_cjsg_contract.py``, que usam a fixture ``txtcaptcha_falso``.
    Duplicar aqui exigiria reconstruir ``OrderedRegistry`` com os 3 GETs de
    PNG + 1 POST DWR; e redundante.
    """

    def test_txtcaptcha_ausente_levanta_o_erro_comum_antes_da_rede(self, txtcaptcha_falso):
        txtcaptcha_falso.ausente()
        request_fn = MagicMock()
        # Também é ``RuntimeError``, o erro que o TJMG levantava antes.
        with pytest.raises(RuntimeError, match=r"TJMG: .*pip install 'juscraper\[captcha\]'") as erro:
            resolver_captcha(request_fn, CAPTCHA_CJSG)
        assert isinstance(erro.value, TxtcaptchaAusenteError)
        # O import e a primeira coisa: nenhum request foi disparado.
        request_fn.assert_not_called()


def test_leitura_vazia_do_captcha_vai_ao_dwr_e_esgota_as_tentativas(txtcaptcha_falso):
    """Sem leitura, o código vazio vai ao DWR, que o recusa, até ``CaptchaEsgotadoError``.

    O DWR recusou o código vazio como um errado ao vivo, em 02/12/2026.
    """
    txtcaptcha_falso.resposta = []
    img_resp = MagicMock(content=b"\x89PNG\r\n\x1a\n fake png bytes")
    recusa = MagicMock(text="dwr.engine._remoteHandleCallback('0','0',false);")
    request_fn = MagicMock(side_effect=[img_resp, recusa] * 3)

    with pytest.raises(CaptchaEsgotadoError):
        exigir_captcha(request_fn, CAPTCHA_CJSG, jsessionid=lambda: "JSID123")

    corpos = [c.kwargs["data"] for c in request_fn.call_args_list if c.args[0] == "POST"]
    assert corpos == [CAPTCHA_CJSG.corpo_dwr("", "JSID123")] * 3


def test_jsessionid_le_o_cookie_do_www5_quando_a_sessao_tem_o_do_www4():
    """Depois de um ``cposg``, a sessao guarda dois ``JSESSIONID``; o da jurisprudencia e o do ``www5``."""
    session = requests.Session()
    session.cookies.set("JSESSIONID", "WWW4", domain="www4.tjmg.jus.br", path="/juridico/sf")
    session.cookies.set("JSESSIONID", "WWW5", domain="www5.tjmg.jus.br", path="/jurisprudencia")

    assert jsessionid(session) == "WWW5"


def test_resolver_captcha_passa_prefixo_e_mascara_do_tjmg(txtcaptcha_falso):
    """O arquivo temporário seguro (#271) é conferido em ``tests/core/test_captcha.py``; aqui, o que o TJMG passa."""
    img_resp = MagicMock()
    img_resp.content = b"\x89PNG\r\n\x1a\n fake png bytes"
    dwr_resp = MagicMock()
    dwr_resp.text = "dwr.engine._remoteHandleCallback('0','0',true);"
    request_fn = MagicMock(side_effect=[img_resp, dwr_resp])
    assert resolver_captcha(request_fn, CAPTCHA_CJSG, jsessionid=lambda: "JSID123") is True

    (leitura,) = txtcaptcha_falso.chamadas
    assert leitura.conteudo == img_resp.content
    assert leitura.opcoes == {"mask": "[0-9]", "length": 5}
    assert leitura.caminho.name.startswith("tjmg_captcha_")


# ---------------------------------------------------------------------------
# fetch_page_revalidating
# ---------------------------------------------------------------------------


def test_revalidacao_com_captcha_falho_levanta_captcha_esgotado(mocker):
    """Captcha que falha na revalidacao apos HTTP 401 levanta CaptchaEsgotadoError e preserva o 401."""
    mocker.patch("juscraper.courts.tjmg.captcha.resolver_captcha", return_value=False)
    resposta_401 = resposta_falsa(status=401)

    def request_fn(_method, url, **_kwargs):
        if url == SEARCH_URL:
            raise requests.HTTPError(response=resposta_401)
        return MagicMock(text=load_sample_bytes("tjmg", "cjsg/form_acordao.html").decode("iso-8859-1"))

    with pytest.raises(CaptchaEsgotadoError, match="after 3 attempts") as erro:
        fetch_page_revalidating(request_fn, requests.Session(), {"numeroRegistro": "11"})

    assert isinstance(erro.value.__context__, requests.HTTPError)
    assert motivo_falha_ou_inesperada(erro.value) == MOTIVO_CAPTCHA_ESGOTADO
