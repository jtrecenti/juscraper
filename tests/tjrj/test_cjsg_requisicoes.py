"""O que o ``cjsg`` do TJRJ envia: corpos inteiros dos POSTs do formulário, headers e timeouts.

Os corpos esperados são literais, e os campos ocultos são lidos do sample por
uma expressão própria do teste, sem o ``build_cjsg_payload`` nem o
``extract_viewstate_fields`` do pacote (o ``_cjsg.py`` monta o corpo esperado
com o próprio builder, e o matcher dele compara a biblioteca com ela mesma).
"""
import re
from collections.abc import Callable

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjrj.client import TJRJScraper
from juscraper.courts.tjrj.download import FORM_URL, RESULT_URL
from tests._helpers import corpo_form_enviado, corpo_json_enviado, load_sample, timeout_enviado, trocar
from tests.tjrj._cjsg import RESULTS_PAGE_URL, add_form_get, add_xhr, form_html

_P = "ctl00$ContentPlaceHolder1$"
_PALAVRAS_BLOQUEADAS = "A;ACIMA;COM;DA;DAS;DE;DO;DOS;E;EM;NA;NAS;NO;NOS;O;PARA;POR;SEM;SOB;SOBRE"


def _oculto(html: str, nome: str) -> str:
    """Valor do ``<input type="hidden">`` ``nome`` do sample."""
    match = re.search(rf'<input type="hidden" name="{re.escape(nome)}" id="[^"]*" value="([^"]*)"', html)
    assert match, nome
    return match.group(1)


def _corpo(html: str, **campos: str) -> dict[str, str]:
    """O corpo do POST do formulário, com os ocultos de ``html`` e os combos de ``campos``."""
    return {
        "__EVENTTARGET": f"{_P}btnPesquisar",
        "__EVENTARGUMENT": "",
        "__LASTFOCUS": "",
        "__VIEWSTATE": _oculto(html, "__VIEWSTATE"),
        "__VIEWSTATEGENERATOR": "17008992",
        "__EVENTVALIDATION": _oculto(html, "__EVENTVALIDATION"),
        f"{_P}hfListaPalavrasBloqueadas": _PALAVRAS_BLOQUEADAS,
        f"{_P}hfCodRamos": "",
        f"{_P}hfCodMags": "",
        f"{_P}hfCodOrgs": "",
        f"{_P}txtTextoPesq": "dano moral",
        f"{_P}cmbOrigem": "1",
        f"{_P}cmbAnoInicio": "2026",
        f"{_P}cmbAnoFim": "2026",
        f"{_P}cmbCompetencia": "1",
        f"{_P}cmbRamo": "",
        f"{_P}cmbMagistrado": "",
        f"{_P}chkAtivo": "on",
        f"{_P}chkInativo": "on",
        f"{_P}cmbOrgaoJulgador": "",
        f"{_P}cmbTipNumeracao": "1",
        f"{_P}txtNumeracao": "",
        f"{_P}chkIntTeor": "on",
        "g-recaptcha-response": "",
        f"{_P}chkAcordao": "on",
        f"{_P}chkDecMon": "on",
        **{(_P + k if k.startswith(("cmb", "hf")) else k): v for k, v in campos.items()},
    }


def _add_busca_sem_matcher() -> None:
    """O POST da busca respondido como o servidor: 302 para a página de resultados com ``PageSeq``."""
    responses.add(
        responses.POST, FORM_URL, status=302,
        headers={"Location": "/EJURIS/ProcessarConsJurisES.aspx?PageSeq=0&Version=1.2.2.3"},
    )
    responses.add(responses.GET, RESULTS_PAGE_URL, body=b"", status=200)


def _sem_campo_oculto(html: str, nome: str) -> str:
    """``html`` sem o ``<input type="hidden">`` ``nome``."""
    tag = re.search(rf'<input type="hidden" name="{re.escape(nome)}"[^>]*>', html)
    assert tag, nome
    return trocar(html, tag.group(0), "")


def _no_select(html: str, campo: str, mudar: Callable[[str], str]) -> str:
    """``html`` com o bloco ``<select>`` de ``campo`` trocado por ``mudar(bloco)``."""
    bloco = re.search(rf'<select[^>]*name="{re.escape(_P + campo)}".*?</select>', html, re.DOTALL)
    assert bloco, campo
    return trocar(html, bloco.group(0), mudar(bloco.group(0)))


def _sem_ocultos_opcionais(html: str) -> str:
    for nome in ("__VIEWSTATEGENERATOR", "__EVENTVALIDATION", f"{_P}hfListaPalavrasBloqueadas"):
        html = _sem_campo_oculto(html, nome)
    return html


@pytest.mark.parametrize(
    ("variante", "filtros", "campos"),
    [
        pytest.param(lambda html: html, {}, {}, id="formulario_do_portal"),
        # ``None`` explícito vale como omitido: ``competencia=None`` não vira o texto ``"None"``.
        pytest.param(
            lambda html: html, {"competencia": None, "ano_inicio": None, "ano_fim": None}, {}, id="none_explicito"
        ),
        # Sem os ocultos que não são o ``__VIEWSTATE``, o corpo os leva vazios.
        pytest.param(
            _sem_ocultos_opcionais, {},
            {"__VIEWSTATEGENERATOR": "", "__EVENTVALIDATION": "", "hfListaPalavrasBloqueadas": ""},
            id="sem_ocultos_opcionais",
        ),
    ],
)
@responses.activate
def test_corpo_inteiro_da_busca_na_origem_do_formulario(mocker, variante, filtros, campos):
    """Origem 1 já vem marcada no formulário: um POST só, com o corpo inteiro e os anos da opção mais nova."""
    mocker.patch("time.sleep")
    add_form_get(variante(form_html()))
    _add_busca_sem_matcher()
    add_xhr(0, "xhr_single_page.json")

    jus.scraper("tjrj").cjsg("dano moral", paginas=1, **filtros)

    assert [chamada.request.method for chamada in responses.calls] == ["GET", "POST", "GET", "POST"]
    assert corpo_form_enviado(responses.calls[1].request) == _corpo(form_html(), **campos)
    assert corpo_json_enviado(responses.calls[3].request) == {"numPagina": 0, "pageSeq": "0"}


@pytest.mark.parametrize(
    ("origem", "postback", "campos"),
    [
        pytest.param(
            "4", lambda: load_sample("tjrj", "cjsg/postback_origem_turma_recursal.html"), {}, id="turma_recursal"
        ),
        # Combo de competência sem opção marcada: a primeira, como no navegador, e não a ``"1"`` de reserva.
        pytest.param(
            "3",
            lambda: trocar(
                load_sample("tjrj", "cjsg/postback_origem_alcada_criminal.html"),
                '<option selected="selected" value="2">', '<option value="2">',
            ),
            {"cmbAnoInicio": "1998", "cmbAnoFim": "1998", "cmbCompetencia": "2"},
            id="alcada_criminal_sem_competencia_marcada",
        ),
    ],
)
@responses.activate
def test_corpo_inteiro_do_postback_de_origem_e_da_busca(mocker, origem, postback, campos):
    """Origem fora da marcada: o postback de troca de origem leva os anos do formulário inicial.

    A busca vai depois com os ocultos devolvidos pelo postback e os combos do formulário da origem.
    """
    mocker.patch("time.sleep")
    html_postback = postback()
    add_form_get()
    responses.add(responses.POST, FORM_URL, body=html_postback, status=200, content_type="text/html; charset=utf-8")
    _add_busca_sem_matcher()
    add_xhr(0, "xhr_turma_recursal.json")

    jus.scraper("tjrj").cjsg("dano moral", origem=origem, paginas=1)

    assert corpo_form_enviado(responses.calls[1].request) == {
        **_corpo(form_html(), cmbOrigem=origem),
        "__EVENTTARGET": f"{_P}cmbOrigem",
    }
    assert corpo_form_enviado(responses.calls[2].request) == _corpo(html_postback, cmbOrigem=origem, **campos)


@responses.activate
def test_filtros_de_magistrado_orgao_e_tipo_no_corpo(mocker):
    mocker.patch("time.sleep")
    add_form_get()
    _add_busca_sem_matcher()
    add_xhr(0, "xhr_single_page.json")

    jus.scraper("tjrj").cjsg(
        "dano moral", paginas=1, ano_inicio=2023, ano_fim=2024, competencia=2,
        magistrado_codigo="13772;16602", orgao_codigo="12290", tipo_acordao=False,
    )

    esperado = _corpo(
        form_html(), cmbAnoInicio="2023", cmbAnoFim="2024", cmbCompetencia="2",
        hfCodMags="13772;16602", hfCodOrgs="12290",
    )
    del esperado[f"{_P}chkAcordao"]
    assert corpo_form_enviado(responses.calls[1].request) == esperado


@pytest.mark.parametrize(
    ("politica", "formulario", "cjsg"),
    [(None, 30, 60), ({"formulario": {"timeout": 5}, "cjsg": {"timeout": 7}}, 5, 7)],
    ids=["perfis_do_raspador", "politica"],
)
@responses.activate
def test_headers_e_timeout_de_cada_pedido(mocker, politica, formulario, cjsg):
    """Formulário e postback vão no perfil ``formulario``; o XHR, no ``cjsg``, com os headers de AJAX."""
    mocker.patch("time.sleep")
    add_form_get()
    responses.add(
        responses.POST, FORM_URL, body=load_sample("tjrj", "cjsg/postback_origem_turma_recursal.html"),
        status=200, content_type="text/html; charset=utf-8",
    )
    _add_busca_sem_matcher()
    add_xhr(0, "xhr_turma_recursal.json")

    jus.scraper("tjrj", politica=politica).cjsg("dano moral", origem="4", paginas=1)

    pedidos = [chamada.request for chamada in responses.calls]
    assert [(p.method, str(p.url).split("?")[0]) for p in pedidos] == [
        ("GET", FORM_URL), ("POST", FORM_URL), ("POST", FORM_URL), ("GET", RESULTS_PAGE_URL), ("POST", RESULT_URL),
    ]
    assert [timeout_enviado(p) for p in (pedidos[0], pedidos[1], pedidos[2], pedidos[4])] == [
        formulario, formulario, formulario, cjsg,
    ]
    assert all(p.headers["User-Agent"] == TJRJScraper.USER_AGENT for p in pedidos)
    assert pedidos[4].headers["Content-Type"] == "application/json; charset=UTF-8"
    assert pedidos[4].headers["X-Requested-With"] == "XMLHttpRequest"
    assert "X-Requested-With" not in pedidos[2].headers


@responses.activate
def test_retomada_grava_a_pasta_e_reabre_sem_rede(mocker, tmp_path):
    mocker.patch("time.sleep")
    add_form_get()
    _add_busca_sem_matcher()
    add_xhr(0, "xhr_page_01.json")
    add_xhr(1, "xhr_page_02.json")
    scraper = jus.scraper("tjrj")

    inteiro = scraper.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path)
    responses.reset()

    assert len(inteiro) == 20
    pd.testing.assert_frame_equal(scraper.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path), inteiro)
    pd.testing.assert_frame_equal(scraper.cjsg_parse(str(tmp_path)), inteiro)
    assert not responses.calls


@responses.activate
def test_formulario_sem_viewstate_no_postback_levanta_com_a_url(mocker):
    """O postback de troca de origem devolve uma página sem os campos ocultos: o erro traz a URL do formulário."""
    mocker.patch("time.sleep")
    add_form_get()
    responses.add(responses.POST, FORM_URL, body="<html><body>Sistema indisponível</body></html>", status=200,
                  content_type="text/html; charset=utf-8")

    with pytest.raises(PaginaInesperadaError, match="TJRJ formulário de busca") as erro:
        jus.scraper("tjrj").cjsg("dano moral", origem="4", paginas=1)

    assert erro.value.url == FORM_URL
    assert len(responses.calls) == 2


_FORMULARIO_INESPERADO = (
    f"TJRJ formulário de busca: a resposta de {FORM_URL} não é o formulário de busca (com __VIEWSTATE e as opções "
    "de ano e de competência): o POST da busca precisa dos campos ocultos e de uma opção de cada combo do "
    "formulário, e sem eles o servidor responde com erro. O portal pode ter mudado de layout."
)


def _sem_value(bloco: str) -> str:
    """O ``<select>`` com as ``<option>`` sem ``value`` (``<option>2026</option>``)."""
    return re.sub(r' value="[^"]*"', "", bloco)


@pytest.mark.parametrize(
    "variante",
    [
        # O ano não sai do maior número de 4 dígitos da página, que pode ser o código de um magistrado.
        pytest.param(lambda html: _no_select(html, "cmbAnoInicio", _sem_value), id="ano_inicio_sem_value"),
        pytest.param(lambda html: _no_select(html, "cmbAnoFim", lambda _bloco: ""), id="sem_ano_fim"),
        # A competência não vira a ``"1"`` de reserva, que a origem pode não oferecer.
        pytest.param(lambda html: _no_select(html, "cmbCompetencia", lambda _bloco: ""), id="sem_competencia"),
    ],
)
@responses.activate
def test_formulario_sem_as_opcoes_de_um_combo_levanta_antes_da_busca(mocker, variante):
    """O formulário sem as opções de um combo que a busca preenche é o portal que mudou: nada é adivinhado."""
    mocker.patch("time.sleep")
    add_form_get(variante(form_html()))

    with pytest.raises(PaginaInesperadaError) as erro:
        jus.scraper("tjrj").cjsg("dano moral", paginas=1)

    assert str(erro.value) == _FORMULARIO_INESPERADO
    assert erro.value.url == FORM_URL
    assert len(responses.calls) == 1


@responses.activate
def test_postback_sem_anos_com_so_ano_fim_levanta_sem_inverter_o_intervalo(mocker):
    """Só ``ano_fim``, e o postback da origem sem as opções de ano: erro, e não a busca com o intervalo invertido."""
    mocker.patch("time.sleep")
    postback = _no_select(load_sample("tjrj", "cjsg/postback_origem_alcada_civel.html"), "cmbAnoInicio", _sem_value)
    add_form_get()
    responses.add(responses.POST, FORM_URL, body=postback, status=200, content_type="text/html; charset=utf-8")

    with pytest.raises(PaginaInesperadaError) as erro:
        jus.scraper("tjrj").cjsg("dano moral", origem="2", ano_fim=1990, paginas=1)

    assert str(erro.value) == _FORMULARIO_INESPERADO
    assert len(responses.calls) == 2


@responses.activate
def test_formulario_inicial_sem_viewstate_levanta_com_a_url(mocker):
    mocker.patch("time.sleep")
    add_form_get("<html><body>Sistema indisponível</body></html>")

    with pytest.raises(PaginaInesperadaError) as erro:
        jus.scraper("tjrj").cjsg("dano moral", paginas=1)

    assert erro.value.url == FORM_URL


@responses.activate
def test_xhr_com_html_no_lugar_do_json_levanta_com_a_url(mocker):
    mocker.patch("time.sleep")
    add_form_get()
    _add_busca_sem_matcher()
    responses.add(responses.POST, RESULT_URL, body=form_html(), status=200, content_type="text/html; charset=utf-8")

    with pytest.raises(PaginaInesperadaError) as erro:
        jus.scraper("tjrj").cjsg("dano moral", paginas=1)

    assert erro.value.url == RESULT_URL
    assert erro.value.pagina == 1
