"""O que o cjsg e o cposg do TJMG enviam ao portal, conferido por inteiro.

Os contratos do TJMG casavam a busca por subconjunto de parâmetros
(``query_param_subset_matcher``) e não olhavam o corpo DWR da validação do
captcha: o teste de mutação mostrou que trocar ou apagar as chaves fixas da
busca, o ``totalLinhas`` da página 1, as listas de seleção das páginas
seguintes e qualquer linha do corpo DWR passava. Aqui a busca e o corpo DWR
são comparados por inteiro com os valores literais, e as respostas são os
samples reais de ``tests/tjmg/samples``.
"""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import CaptchaEsgotadoError, PaginaInesperadaError
from juscraper.courts.tjmg.download import _build_params
from juscraper.courts.tjmg.schemas import InputCJSGTJMG
from tests._helpers import chamadas_para, load_sample_bytes, trocar, urls_enviadas
from tests.tjmg._helpers import (
    IMAGEM_URL,
    NUMEROS_401,
    PARTES_URL,
    RESULTADO_URL,
    SEARCH_URL,
    TAMANHO_DOS_SAMPLES,
    add_busca,
    add_captcha,
    add_captcha_cposg,
    add_cposg,
    add_dwr,
    add_form,
    add_sessao,
)

_DATAS = {"data_julgamento_inicio": "01/01/2025", "data_julgamento_fim": "31/01/2025"}

# Os parâmetros fixos da busca, que o backend exige mesmo vazios.
_FIXOS = {
    "codigoOrgaoJulgador": "",
    "codigoCompostoRelator": "",
    "classe": "",
    "codigoAssunto": "",
    "siglaLegislativa": "",
    "referenciaLegislativa": "Clique na lupa para pesquisar as referências cadastradas...",
    "numeroRefLegislativa": "",
    "anoRefLegislativa": "",
    "legislacao": "",
    "norma": "",
    "descNorma": "",
    "complemento_1": "",
    "listaPesquisa": "",
    "descricaoTextosLegais": "",
    "observacoes": "",
    "pesquisaPalavras": "Pesquisar",
}


def test_build_params_por_inteiro():
    inp = InputCJSGTJMG(
        pesquisa="dano moral",
        data_julgamento_inicio="01/01/2025",
        data_julgamento_fim="31/01/2025",
        data_publicacao_inicio="02/01/2025",
        data_publicacao_fim="28/02/2025",
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
    )

    assert _build_params(inp, 2, 1905, {"listaRelator": ["0-11643"]}) == {
        "numeroRegistro": "11",
        "totalLinhas": "1905",
        "paginaNumero": "2",
        "palavras": "dano moral",
        "pesquisarPor": "ementa",
        "orderByData": "2",
        "dataPublicacaoInicial": "02/01/2025",
        "dataPublicacaoFinal": "28/02/2025",
        "dataJulgamentoInicial": "01/01/2025",
        "dataJulgamentoFinal": "31/01/2025",
        "linhasPorPagina": "10",
        **_FIXOS,
        "listaRelator": ["0-11643"],
    }


def test_build_params_sem_palavras_vai_vazio():
    """A busca só pelo relator manda ``palavras`` vazio, e não outro texto."""
    inp = InputCJSGTJMG.model_validate(
        {"pesquisa": "", "relator": "Newton Teixeira Carvalho", "data_julgamento_inicio": "01/03/2024"}
    )

    assert _build_params(inp, 1, 1)["palavras"] == ""


def _consultas() -> list[dict[str, list[str]]]:
    return [
        parse_qs(urlparse(url).query, keep_blank_values=True, encoding="iso-8859-1")
        for url in urls_enviadas() if url.startswith(SEARCH_URL)
    ]


def _busca_esperada(numero: str, total: str, pagina: str) -> dict[str, list[str]]:
    return {
        "numeroRegistro": [numero],
        "totalLinhas": [total],
        "paginaNumero": [pagina],
        "palavras": ["dano moral"],
        "pesquisarPor": ["ementa"],
        "orderByData": ["2"],
        "dataPublicacaoInicial": [""],
        "dataPublicacaoFinal": [""],
        "dataJulgamentoInicial": ["01/01/2025"],
        "dataJulgamentoFinal": ["31/01/2025"],
        "linhasPorPagina": ["10"],
        **{chave: [valor] for chave, valor in _FIXOS.items()},
        "listaRelator": ["0-11643"],
    }


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_busca_enviada_por_inteiro_nas_duas_paginas(mocker):
    """A página 1 vai com ``totalLinhas=1``; a 2, com o total da 1 (1.905) e a lista do relator também."""
    mocker.patch("time.sleep")
    add_form()
    add_sessao()
    add_busca("results_normal_page_01.html", {"numeroRegistro": "1"})
    add_busca("results_normal_page_02.html", {"numeroRegistro": "11"})

    jus.scraper("tjmg").cjsg(
        "dano moral",
        paginas=range(1, 3),
        relator="Newton Teixeira Carvalho",
        data_julgamento_inicio="01/01/2025",
        data_julgamento_fim="31/01/2025",
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
    )

    assert _consultas() == [_busca_esperada("1", "1", "1"), _busca_esperada("11", "1905", "2")]


@pytest.mark.parametrize(
    ("pesquisa", "palavras"),
    [
        ("usucapião", "palavras=usucapi%E3o&"),
        ("usucapião extraordinária", "palavras=usucapi%E3o+extraordin%E1ria&"),
        ("usucapião “urbana”", "palavras=usucapi%E3o+%26%238220%3Burbana%26%238221%3B&"),
    ],
    ids=["acento", "duas-palavras", "fora-do-latin-1"],
)
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_envia_o_acento_na_codificacao_do_portal(pesquisa, palavras):
    """O portal lê a consulta em ISO-8859-1: em UTF-8, o termo com acento voltava com zero resultados."""
    add_sessao()
    add_busca("single_page.html")

    jus.scraper("tjmg", sleep_time=0).cjsg_download(pesquisa, paginas=1, **_DATAS, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    [busca] = [url for url in urls_enviadas() if url.startswith(SEARCH_URL)]
    assert palavras in busca
    assert "refer%EAncias" in busca


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_download_devolve_a_pagina_como_veio():
    """A página baixada volta inteira, com o cabeçalho e os acórdãos como no sample."""
    add_sessao()
    add_busca("single_page.html")

    paginas = jus.scraper("tjmg", sleep_time=0).cjsg_download(
        "dano moral", paginas=1, **_DATAS, tamanho_pagina=TAMANHO_DOS_SAMPLES
    )

    assert paginas == [load_sample_bytes("tjmg", "cjsg/single_page.html").decode("iso-8859-1")]


# O portal recusa pedidos sem o User-Agent do Chrome; todo pedido, do formulário à página de partes, vai com ele.
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
)

_CORPO_DWR_CJSG = (
    "callCount=1\n"
    "page=/jurisprudencia/captcha.do\n"
    "httpSessionId={jsessionid}\n"
    "scriptSessionId=juscrapertjmgsession\n"
    "c0-scriptName=ValidacaoCaptchaAction\n"
    "c0-methodName=isCaptchaValid\n"
    "c0-id=0\n"
    "c0-param0=string:12345\n"
    "batchId=0\n"
)


@pytest.mark.parametrize(
    ("cookie", "jsessionid"),
    [("JSESSIONID=0A1B2C3D; Path=/jurisprudencia", "0A1B2C3D"), (None, "")],
    ids=["com-cookie", "sem-cookie"],
)
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_corpo_dwr_por_inteiro(cookie, jsessionid):
    """O DWR 2 do ``www5`` leva o ``JSESSIONID`` que veio com a imagem; sem o cookie, ``httpSessionId`` vai vazio."""
    responses.add(
        responses.GET,
        IMAGEM_URL,
        body=load_sample_bytes("tjmg", "cjsg/captcha.png"),
        content_type="image/png",
        headers={"Set-Cookie": cookie} if cookie else None,
    )
    add_dwr()
    add_busca("no_results.html")

    jus.scraper("tjmg", sleep_time=0).cjsg("dano moral", paginas=1, **_DATAS, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    [dwr] = chamadas_para("isCaptchaValid.dwr")
    assert dwr.body == _CORPO_DWR_CJSG.format(jsessionid=jsessionid)
    assert dwr.headers["Content-Type"] == "text/plain"
    assert {chamada.request.headers["User-Agent"] for chamada in responses.calls} == {_USER_AGENT}


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cjsg_captcha_recusado_tenta_tres_vezes():
    """Com o DWR recusando o código (a resposta real com ``false``), são 3 imagens e 3 validações, e a busca não sai."""
    dwr = load_sample_bytes("tjmg", "cjsg/dwr_validate.txt")
    add_captcha()
    add_dwr(body=trocar(dwr, b"'0','0',true", b"'0','0',false"))

    with pytest.raises(CaptchaEsgotadoError, match="after 3 attempts"):
        jus.scraper("tjmg", sleep_time=0).cjsg("dano moral", paginas=1, **_DATAS, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(chamadas_para("isCaptchaValid.dwr")) == 3
    assert len(chamadas_para("captcha.svl")) == 3
    assert not chamadas_para(SEARCH_URL)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_1_que_nao_e_a_lista_diz_a_pagina_e_a_url():
    """O formulário de volta no lugar da lista: o erro diz que é a página 1 e a URL da busca."""
    add_sessao()
    add_busca("form_acordao.html")

    with pytest.raises(PaginaInesperadaError) as exc:
        jus.scraper("tjmg", sleep_time=0).cjsg("dano moral", paginas=1, **_DATAS, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert (exc.value.pagina, exc.value.url) == (1, SEARCH_URL)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_lista_categorizada_que_nao_e_a_lista_diz_a_pagina_e_a_url():
    """A busca categorizada e, na página 1 da primeira lista, o formulário: o erro diz a página 1 e a URL."""
    add_sessao()
    add_busca("categorizada.html", {"numeroRegistro": "1"})
    add_busca("form_acordao.html", {"numeroRegistro": "1"})

    with pytest.raises(PaginaInesperadaError) as exc:
        jus.scraper("tjmg", sleep_time=0).cjsg("usucapiao", paginas=1, **_DATAS, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert (exc.value.pagina, exc.value.url) == (1, SEARCH_URL)


@responses.activate(registry=OrderedRegistry)
def test_relator_fora_do_formulario_diz_quem_fala_e_o_filtro():
    """A mensagem conta as opções do formulário sem o "Selecione...", que vem sem código."""
    add_form()

    with pytest.raises(ValueError, match=r"^TJMG cjsg: relator ") as exc:
        jus.scraper("tjmg").cjsg("dano moral", paginas=1, relator="Newton Carvalho", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert str(exc.value) == (
        "TJMG cjsg: relator 'Newton Carvalho' não está no formulário (581 opções). Os nomes mais parecidos: "
        "['Alexandre Victor de Carvalho', 'José de Carvalho Barbosa', 'Marlúcio Teixeira de Carvalho (JD)', "
        "'Newton Teixeira Carvalho', 'Roberta Araújo de Carvalho Maciel (JD)']."
    )


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_listas_da_busca_categorizada_vao_com_total_1_na_pagina_1():
    """A página 1 de cada lista da categorizada vai com ``totalLinhas=1``, como a da busca, e o parâmetro dela."""
    add_sessao()
    add_busca("categorizada.html")
    add_busca("categorizada_repetitivos.html")
    add_busca("categorizada_acordaos_page_01.html")

    df = jus.scraper("tjmg", sleep_time=0).cjsg("usucapiao", paginas=1, **_DATAS, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    listas = ("paginaNumero", "totalLinhas", "listaClasse", "excluirRepetitivos")
    assert [tuple(consulta.get(chave) for chave in listas) for consulta in _consultas()] == [
        (["1"], ["1"], None, None),
        (["1"], ["1"], ["600"], None),
        (["1"], ["1"], None, ["true"]),
    ]
    assert len(df) == 11


# ---------------------------------------------------------------------------
# cposg
# ---------------------------------------------------------------------------

_CORPO_DWR_CPOSG = (
    "callCount=1\n"
    "nextReverseAjaxIndex=0\n"
    "c0-scriptName=ValidacaoCaptchaAction\n"
    "c0-methodName=isCaptchaValid\n"
    "c0-id=0\n"
    "c0-param0=string:12345\n"
    "batchId=0\n"
    "instanceId=0\n"
    "page=%2Fjuridico%2Fsf%2Fproc_massiva2.jsp\n"
    "scriptSessionId=\n"
    "windowName=\n"
)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_corpo_dwr_por_inteiro():
    """O 401 do resultado leva à validação pelo DWR 3 do ``www4``, com o corpo inteiro abaixo."""
    add_cposg(RESULTADO_URL, "00003597920208130205", status=401)
    add_cposg(RESULTADO_URL, "00003597920208130205", "resultado_single")
    add_cposg(PARTES_URL, "10000264083767001", "partes_single")
    add_captcha_cposg()

    df = jus.scraper("tjmg", sleep_time=0).cposg("0000359-79.2020.8.13.0205")

    [dwr] = chamadas_para("isCaptchaValid.dwr")
    assert dwr.body == _CORPO_DWR_CPOSG
    assert dwr.headers["Content-Type"] == "text/plain"
    assert {chamada.request.headers["User-Agent"] for chamada in responses.calls} == {_USER_AGENT}
    assert df["processo_interno"].tolist() == ["1.0000.26.408376-7/001"]


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_falha_que_nao_e_de_captcha_volta_a_contagem_a_zero(mocker):
    """Captcha, 500, captcha, captcha: a contagem volta a 0 no 500 e fica em 2, e o quinto número é consultado."""
    mocker.patch("time.sleep")
    add_cposg(RESULTADO_URL, NUMEROS_401[0], status=401)
    for _ in range(jus.scraper("tjmg").perfis_http["cposg"].max_retries):
        add_cposg(RESULTADO_URL, NUMEROS_401[1], status=500)
    add_cposg(RESULTADO_URL, NUMEROS_401[2], status=401)
    add_cposg(RESULTADO_URL, NUMEROS_401[3], status=401)
    add_cposg(RESULTADO_URL, "00003597920208130205", "resultado_single")
    add_cposg(PARTES_URL, "10000264083767001", "partes_single")
    add_captcha_cposg(recusado=True)

    with pytest.warns(UserWarning, match="4 consulta") as avisos:
        df = jus.scraper("tjmg", sleep_time=0).cposg([*NUMEROS_401, "00003597920208130205"])

    (aviso,) = [aviso for aviso in avisos if "4 consulta" in str(aviso.message)]
    assert "lote parou" not in str(aviso.message)
    assert df["motivo_falha"].tolist() == [
        "captcha_esgotado", "retry_esgotado_500", "captcha_esgotado", "captcha_esgotado", None,
    ]
    assert df["processo_interno"].iloc[4] == "1.0000.26.408376-7/001"


@responses.activate
def test_cposg_download_item_invalido_por_inteiro():
    """O número inválido sai no formato de todo item, sem pedido."""
    with pytest.warns(UserWarning, match="entrada_invalida"):
        itens = jus.scraper("tjmg", sleep_time=0).cposg_download(["123"])

    assert itens == [
        {
            "id_cnj": "123",
            "resultado": None,
            "partes": {},
            "motivo_falha": "entrada_invalida",
            "motivo_falha_partes": {},
        }
    ]
    assert not responses.calls
