"""Granular characterization tests for the TJPR CJSG parser."""
from __future__ import annotations

import warnings
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest
import requests
from bs4 import BeautifulSoup

import juscraper.core.html as modulo_html
from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.courts.tjpr.download import VISUALIZAR_URL, completar_pagina
from juscraper.courts.tjpr.exceptions import EmentaPendenteWarning
from juscraper.courts.tjpr.inteiro_teor import SELECIONADAS_URL
from juscraper.courts.tjpr.parse import EMENTA_PENDENTE, _ementa_pendente, cjsg_parse, ementas_cortadas
from tests._helpers import load_sample, trocar

EXPECTED_COLUMNS = ["processo", "orgao_julgador", "instancia", "relator", "data_julgamento", "ementa"]
TRUNCATED_WITH_ID = "Resumo truncado. Leia mais..."
TRUNCATED_WITHOUT_INPUT = "Resumo sem id documental. Leia mais..."
TRUNCATED_WITHOUT_VALUE = "Resumo com id sem valor. Leia mais..."

# HTML mínimo com as bordas da tabela de resultados que as páginas reais
# gravadas não reproduzem: metadados em ``<div>`` ou em texto irmão do
# ``<span>``, linha sem metadados, ementa truncada ("Leia mais...") com id,
# sem ``<input>`` e com ``<input>`` sem valor, e linha sem a célula da ementa.
# O ``#navigator`` marca a página de resultados, que o parser confere.
# Não é resposta do portal; por isso fica aqui e não em ``samples/``.
PAGINA_COM_BORDAS = """\
<div id="navigator"></div>
<table class="resultTable jurisprudencia">
    <tr>
        <th>Tipo</th>
        <th>Ementa</th>
    </tr>
    <tr>
        <td>
            <input name="idsSelecionados" value="link-id">
            <a class="decisao negrito"><div><div>0000001-11.2024.8.16.0001</div></div></a>
            <div>Relator: Relator Inline</div>
            <div>Órgão Julgador: Câmara Inline</div>
            <div>Data Julgamento: 01/02/2024</div>
        </td>
        <td>Ementa curta sem expansão.</td>
    </tr>
    <tr>
        <td>
            <input name="idsSelecionados" value="222">
            <div><span>Processo:</span><div>0000002-22.2024.8.16.0002</div></div>
            <span>Relator:</span> Relator Irmão
            <div>Órgão Julgador: Câmara Irmã</div>
            <span>Data Julgamento:</span> 03/04/2024
        </td>
        <td>Resumo truncado. Leia mais...</td>
    </tr>
    <tr>
        <td><div>Metadados ausentes</div></td>
        <td>Ementa sem metadados.</td>
    </tr>
    <tr>
        <td>
            <div><span>Processo:</span><div>0000003-33.2024.8.16.0003</div></div>
            <span>Relator:</span> Relator Sem Id
            <div>Órgão Julgador: Câmara Sem Id</div>
            <span>Data Julgamento:</span> 05/06/2024
        </td>
        <td>Resumo sem id documental. Leia mais...</td>
    </tr>
    <tr>
        <td>
            <input name="idsSelecionados">
            <div><span>Processo:</span><div>0000004-44.2024.8.16.0004</div></div>
            <span>Relator:</span> Relator Id Vazio
            <div>Órgão Julgador: Câmara Id Vazio</div>
            <span>Data Julgamento:</span> 07/08/2024
        </td>
        <td>Resumo com id sem valor. Leia mais...</td>
    </tr>
    <tr>
        <td>Linha sem a célula de ementa.</td>
    </tr>
</table>
"""


def test_cjsg_parse_preserves_row_variants_and_exact_dtypes():
    # O parser devolve o que o pandas da vez produzir; o metodo publico passa a
    # saida por ``_texto_ausente_como_none``, que mantem texto ausente como
    # None tambem no pandas 3. O teste confere o valor que o usuario recebe.
    result = _texto_ausente_como_none(
        cjsg_parse([PAGINA_COM_BORDAS])
    )

    colunas = [*EXPECTED_COLUMNS, "id_documento", "tipo_decisao", "tipo_decisao_portal", "url_documento"]
    assert result.columns.tolist() == colunas
    assert result.dtypes.astype(str).to_dict() == dict.fromkeys(colunas, "object")
    # Sem o ``<input>`` ou sem o link da decisão, as colunas dela saem vazias.
    assert result["id_documento"].tolist() == ["link-id", "222", None, None, None]
    assert result[["tipo_decisao", "tipo_decisao_portal", "url_documento"]].isna().all().all()
    result = result[EXPECTED_COLUMNS]
    assert result.shape == (5, 6)
    assert result.loc[0].to_dict() == {
        "processo": "0000001-11.2024.8.16.0001",
        "orgao_julgador": "Câmara Inline",
        "instancia": "segundo_grau",
        "relator": "Relator Inline",
        "data_julgamento": date(2024, 2, 1),
        "ementa": "Ementa curta sem expansão.",
    }
    assert result.loc[1].to_dict() == {
        "processo": "0000002-22.2024.8.16.0002",
        "orgao_julgador": "Câmara Irmã",
        "instancia": "segundo_grau",
        "relator": "Relator Irmão",
        "data_julgamento": date(2024, 4, 3),
        "ementa": TRUNCATED_WITH_ID,
    }
    assert [result[coluna].loc[2] for coluna in ("processo", "orgao_julgador", "relator")] == ["", "", ""]
    assert pd.isna(result["data_julgamento"].loc[2])
    assert result.loc[2, "ementa"] == "Ementa sem metadados."
    assert result.loc[3].to_dict() == {
        "processo": "0000003-33.2024.8.16.0003",
        "orgao_julgador": "Câmara Sem Id",
        "instancia": "segundo_grau",
        "relator": "Relator Sem Id",
        "data_julgamento": date(2024, 6, 5),
        "ementa": TRUNCATED_WITHOUT_INPUT,
    }
    assert result.loc[4].to_dict() == {
        "processo": "0000004-44.2024.8.16.0004",
        "orgao_julgador": "Câmara Id Vazio",
        "instancia": "segundo_grau",
        "relator": "Relator Id Vazio",
        "data_julgamento": date(2024, 8, 7),
        "ementa": TRUNCATED_WITHOUT_VALUE,
    }


def test_cjsg_parse_ignores_corte_idh_row_and_keeps_judicial_results():
    result = cjsg_parse([load_sample("tjpr", "cjsg/results_normal_page_02.html")])

    # A página traz 50 linhas: 40 do TJPR e 10 da Corte IDH.
    assert len(result) == 40
    assert result["processo"].eq("0037484-81.2017.8.16.0018").any()
    assert not result["ementa"].str.contains("Mota Abarullo", case=False).any(), (
        "a linha da Corte IDH 'Caso: Mota Abarullo e Outros Vs. Venezuela' "
        "foi incluída como resultado judicial"
    )


def _portal(mocker, resposta_do_get):
    """O ``request_fn`` em que a página das selecionadas traz a decisão 222 sem o trecho da lista."""
    pagina = (
        '<input name="idsSelecionadosImp" value="222">'
        '<div id="ementa222">Outra ementa.</div>\n<div style="display: none;" id="ementaRef222">'
    )

    def pedir(method, _url, **_kwargs):
        if method == "POST":
            return SimpleNamespace(text=pagina)
        if isinstance(resposta_do_get, Exception):
            raise resposta_do_get
        return SimpleNamespace(text=resposta_do_get)

    return mocker.Mock(side_effect=pedir)


def _so_as_selecionadas(pagina):
    """O ``request_fn`` que responde ``pagina`` ao pedido das selecionadas e falha em qualquer outro."""

    def pedir(method, url, **_kwargs):
        assert (method, url) == ("POST", SELECIONADAS_URL)
        return SimpleNamespace(text=pagina)

    return pedir


@pytest.mark.parametrize("criterio", ["dano moral", ""])
def test_ementa_que_nao_casa_vem_do_pedido_individual(mocker, criterio):
    # Texto puro, com quebra de linha própria e o destaque no meio da palavra.
    request_fn = _portal(mocker, "Ementa <span class='high'>DANO</span>S MORAIS\nSegunda linha\n")

    result = cjsg_parse([completar_pagina(PAGINA_COM_BORDAS, request_fn, criterio)])

    assert result.loc[0, "ementa"] == "Ementa curta sem expansão."
    assert result.loc[1, "ementa"] == "Ementa DANOS MORAIS\nSegunda linha"
    # Linhas com "Leia mais..." sem id documental utilizável ficam truncadas, sem requisição.
    assert result.loc[3, "ementa"] == TRUNCATED_WITHOUT_INPUT
    assert result.loc[4, "ementa"] == TRUNCATED_WITHOUT_VALUE
    assert [chamada.args[0] for chamada in request_fn.call_args_list] == ["POST", "GET"]
    assert request_fn.call_args.args == ("GET", VISUALIZAR_URL)
    assert request_fn.call_args.kwargs["params"] == {
        "actionType": "exibirTextoCompleto",
        "idProcesso": "222",
        "criterio": criterio,
    }


@pytest.mark.parametrize(
    "corpo",
    [
        pytest.param(load_sample("tjpr", "cjsg/pagina_intranet.html"), id="pagina-do-portal"),
        pytest.param("<div>javax.servlet.ServletException</div>", id="fragmento-html"),
    ],
)
def test_pagina_do_portal_no_lugar_da_ementa_levanta(mocker, corpo):
    """É falha passageira do portal: a ementa cortada não vai para a ``retomada`` como definitiva.

    ``pagina_intranet.html`` é o que ``pesquisa.do?actionType=exibirTextoCompleto``
    devolvia no lugar da ementa.
    """
    with pytest.raises(PaginaInesperadaError, match="'222' trouxe uma página do portal"):
        completar_pagina(PAGINA_COM_BORDAS, _portal(mocker, corpo), "dano moral")


def test_resposta_vazia_deixa_a_ementa_cortada_com_aviso(mocker):
    """``visualizarDecisao.do`` responde vazio a id desconhecido: a ementa fica como a lista a traz."""
    request_fn = _portal(mocker, "")
    completada = completar_pagina(PAGINA_COM_BORDAS, request_fn, "dano moral")

    with pytest.warns(UserWarning, match=r"1 ementa\(s\) saem cortadas.*São as dos ids 222\."):
        result = cjsg_parse([completada])

    assert result.loc[1, "ementa"] == TRUNCATED_WITH_ID
    # O portal já respondeu que não a tem: a página não a pede de novo.
    n_pedidos = request_fn.call_count
    assert completar_pagina(completada, request_fn, "dano moral") == completada
    assert request_fn.call_count == n_pedidos


@pytest.mark.parametrize(
    "erro",
    [
        pytest.param(requests.RequestException("indisponível"), id="rede"),
        pytest.param(AttributeError("contrato inválido"), id="raspador"),
        pytest.param(BotChallengeBlockedError("TJPR", "https://portal", bot_manager="CloudFront"), id="bloqueio"),
    ],
)
def test_falha_ao_pedir_a_ementa_sobe(mocker, erro):
    """A página com a ementa cortada não passa por completa: a falha é da página, que a ``retomada`` pede de novo."""
    with pytest.raises(type(erro)):
        completar_pagina(PAGINA_COM_BORDAS, _portal(mocker, erro), "dano moral")


def test_ementa_da_pagina_das_selecionadas_sai_como_na_lista():
    """Resposta real para as 3 linhas cortadas do ``single_page.html``, sem nenhum pedido individual."""
    lista = load_sample("tjpr", "cjsg/single_page.html")
    selecionadas = load_sample("tjpr", "cjsg/ementas_das_selecionadas.html")
    cortadas = {cortada.id_registro: cortada.trecho for cortada in ementas_cortadas(lista, incluir_corte_idh=False)}

    df = cjsg_parse([completar_pagina(lista, _so_as_selecionadas(selecionadas), "quilombola")])

    ementas = df.set_index("id_documento")["ementa"]
    assert len(cortadas) == 3
    for id_documento, trecho in cortadas.items():
        assert ementas[id_documento].startswith(trecho)
        assert len(ementas[id_documento]) > len(trecho) + 50
    assert not ementas.dropna().str.contains(r"\.\.\.$|<|\xa0|\s{2}").any()


def test_ementa_da_pagina_das_selecionadas_perde_o_dispositivo_e_os_espacos_repetidos():
    """Como o portal a dá sozinha: sem o "DECISÃO: ... EMENTA:" e com um espaço por sequência de espaços.

    A quebra simples e o espaço estreito (U+202F), que não é ASCII, ficam.
    """
    lista = trocar(
        PAGINA_COM_BORDAS,
        "<td>Resumo truncado. Leia mais...</td>",
        '<td><div id="ementa222">APELAÇÃO CÍVEL - <span class="high">DANO</span>S...</div><a>Leia mais..</a></td>',
    )
    bruta = (
        "DECISÃO: ACORDAM, à unanimidade.\r\nEMENTA: APELAÇÃO  CÍVEL - DANOS \r\nMORAIS.\xa0"
        " 1.\xa0Um.\u202f\n2. Dois. "
    )
    selecionadas = (
        f'<input name="idsSelecionadosImp" value="222"><div id="ementa222">{bruta}</div>\n'
        '<div style="display: none;" id="ementaRef222">'
    )

    df = cjsg_parse([completar_pagina(lista, _so_as_selecionadas(selecionadas), "")])

    assert df.loc[1, "ementa"] == "APELAÇÃO CÍVEL - DANOS MORAIS. 1. Um.\u202f\n2. Dois."


def test_ementa_unica_que_nao_vem_nas_selecionadas_e_pedida_sozinha(mocker):
    """Com uma só pedida, a página sem ela não é sinal de página trocada."""
    request_fn = mocker.Mock(side_effect=[SimpleNamespace(text="<html></html>"), SimpleNamespace(text="Inteira.")])

    df = cjsg_parse([completar_pagina(PAGINA_COM_BORDAS, request_fn, "")])

    assert df.loc[1, "ementa"] == "Inteira."


def test_ementa_mantem_o_menor_e_o_e_comercial_que_o_portal_nao_escapa(mocker):
    request_fn = _portal(mocker, "Site <http://x.y/z?a=1&copy=2> e <span class='high'>DANO</span>S.")

    df = cjsg_parse([completar_pagina(PAGINA_COM_BORDAS, request_fn, "")])

    assert df.loc[1, "ementa"] == "Site <http://x.y/z?a=1&copy=2> e DANOS."


def test_decisao_sem_ementa_sai_ausente():
    """Monocrática com o ``div#ementa<id>`` vazio sai com ementa ausente, não ``""``.

    Sample real da busca sem termo: 33 das 40 linhas do TJ vêm sem ementa, e
    uma traz o aviso do portal de ementa ainda não liberada, que também sai
    ausente, com ``EmentaPendenteWarning``.
    """
    html = load_sample("tjpr", "cjsg/results_sem_termo.html")
    tabela = BeautifulSoup(html, "html.parser").select_one("table.resultTable.jurisprudencia")
    assert tabela is not None
    # Linhas do TJ (as da Corte IDH ficam de fora no default): células de dados e de ementa.
    celulas = [
        linha.find_all("td")[:2] for linha in tabela.find_all("tr")[1:]
        if not linha.find("input", {"name": "idsSelecionadosCidh"})
    ]

    with pytest.warns(EmentaPendenteWarning, match=r"1 de 40 decisão\(ões\) sem ementa liberada"):
        df = cjsg_parse([html])

    assert len(df) == len(celulas)
    for ementa, (dados_td, ementa_td) in zip(df["ementa"], celulas, strict=True):
        texto = ementa_td.get_text(strip=True)
        if texto == EMENTA_PENDENTE:
            assert pd.isna(ementa)
        elif texto:
            assert isinstance(ementa, str)
            assert ementa
        else:
            assert pd.isna(ementa)
            assert "Decisão monocrática" in dados_td.get_text()
    assert df["ementa"].isna().sum() == 34
    assert not df["ementa"].str.contains("pendente de análise", na=False).any()


def test_pagina_sem_ementa_pendente_nao_avisa():
    """Página sem o aviso do portal não emite ``EmentaPendenteWarning``, que a suíte ignora."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", EmentaPendenteWarning)
        df = cjsg_parse([load_sample("tjpr", "cjsg/results_normal_page_01.html")])

    assert not df.empty


@pytest.mark.parametrize(
    ("texto", "pendente"),
    [
        (EMENTA_PENDENTE, True),
        ("  conteúdo PENDENTE de análise e liberação\n  para consulta pública. ", True),
        ("Conteudo pendente de analise e liberacao para consulta publica.", True),
        ("APELAÇÃO CÍVEL. Conteúdo pendente de análise.", False),
    ],
)
def test_ementa_pendente_ignora_caixa_acento_e_espacos(texto, pendente):
    """O aviso de ementa não liberada é reconhecido pela chave de comparação, não pelo texto exato."""
    assert _ementa_pendente(texto) is pendente


def test_cjsg_parse_nao_compila_seletor_css_por_decisao():
    """O id ``div#ementa<id>`` não entra no cache de seletores CSS, evitando crescimento por decisão."""
    modulo_html._compilar_css.cache_clear()  # noqa: SLF001 - mede o crescimento do cache sob teste
    modulo_html._compilar_css_primeiro.cache_clear()  # noqa: SLF001 - mede o crescimento do cache sob teste
    df = cjsg_parse(
        [
            load_sample("tjpr", "cjsg/results_normal_page_01.html"),
            load_sample("tjpr", "cjsg/results_normal_page_02.html"),
        ]
    )

    assert len(df) == 80
    assert modulo_html._compilar_css.cache_info().currsize <= 10  # noqa: SLF001 - mede o cache sob teste
    assert modulo_html._compilar_css_primeiro.cache_info().currsize <= 10  # noqa: SLF001 - mede o cache sob teste
