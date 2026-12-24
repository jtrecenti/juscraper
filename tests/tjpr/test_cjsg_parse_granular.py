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
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.courts.tjpr.download import VISUALIZAR_URL, buscador_de_ementa
from juscraper.courts.tjpr.exceptions import EmentaPendenteWarning
from juscraper.courts.tjpr.parse import EMENTA_PENDENTE, _ementa_pendente, cjsg_parse
from tests._helpers import load_sample

EXPECTED_COLUMNS = ["processo", "orgao_julgador", "relator", "data_julgamento", "ementa"]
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
            <input name="idsSelecionados" value="div-id">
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
        cjsg_parse(
            [PAGINA_COM_BORDAS],
            criterio=None,
        )
    )

    colunas = [*EXPECTED_COLUMNS, "id_documento", "tipo_decisao", "url_documento"]
    assert result.columns.tolist() == colunas
    assert result.dtypes.astype(str).to_dict() == dict.fromkeys(colunas, "object")
    # Sem o ``<input>`` ou sem o link da decisão, as colunas dela saem vazias.
    assert result["id_documento"].tolist() == ["link-id", "div-id", None, None, None]
    assert result[["tipo_decisao", "url_documento"]].isna().all().all()
    result = result[EXPECTED_COLUMNS]
    assert result.shape == (5, 5)
    assert result.loc[0].to_dict() == {
        "processo": "0000001-11.2024.8.16.0001",
        "orgao_julgador": "Câmara Inline",
        "relator": "Relator Inline",
        "data_julgamento": date(2024, 2, 1),
        "ementa": "Ementa curta sem expansão.",
    }
    assert result.loc[1].to_dict() == {
        "processo": "0000002-22.2024.8.16.0002",
        "orgao_julgador": "Câmara Irmã",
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
        "relator": "Relator Sem Id",
        "data_julgamento": date(2024, 6, 5),
        "ementa": TRUNCATED_WITHOUT_INPUT,
    }
    assert result.loc[4].to_dict() == {
        "processo": "0000004-44.2024.8.16.0004",
        "orgao_julgador": "Câmara Id Vazio",
        "relator": "Relator Id Vazio",
        "data_julgamento": date(2024, 8, 7),
        "ementa": TRUNCATED_WITHOUT_VALUE,
    }


def test_cjsg_parse_ignores_corte_idh_row_and_keeps_judicial_results():
    result = cjsg_parse(
        [load_sample("tjpr", "cjsg/results_normal_page_02.html")],
        criterio=None,
    )

    # A página traz 50 linhas: 40 do TJPR e 10 da Corte IDH.
    assert len(result) == 40
    assert result["processo"].eq("0037484-81.2017.8.16.0018").any()
    assert not result["ementa"].str.contains("Mota Abarullo", case=False).any(), (
        "a linha da Corte IDH 'Caso: Mota Abarullo e Outros Vs. Venezuela' "
        "foi incluída como resultado judicial"
    )


@pytest.mark.parametrize(("criterio", "criterio_enviado"), [("dano moral", "dano moral"), (None, ""), ("", "")])
def test_cjsg_parse_fetches_full_ementa_with_injected_request(mocker, criterio, criterio_enviado):
    # Texto puro, com quebra de linha própria e o destaque no meio da palavra.
    request_fn = mocker.Mock(
        return_value=SimpleNamespace(text="Ementa <span class='high'>DANO</span>S MORAIS\nSegunda linha\n")
    )

    result = cjsg_parse(
        [PAGINA_COM_BORDAS],
        criterio=criterio,
        buscar_ementa=buscador_de_ementa(request_fn),
    )

    assert result.loc[0, "ementa"] == "Ementa curta sem expansão."
    assert result.loc[1, "ementa"] == "Ementa DANOS MORAIS\nSegunda linha"
    # Linhas com "Leia mais..." sem id documental utilizável ficam truncadas, sem requisição.
    assert result.loc[3, "ementa"] == TRUNCATED_WITHOUT_INPUT
    assert result.loc[4, "ementa"] == TRUNCATED_WITHOUT_VALUE
    request_fn.assert_called_once()
    method, url = request_fn.call_args.args
    assert method == "GET"
    assert url == VISUALIZAR_URL
    assert request_fn.call_args.kwargs["params"] == {
        "actionType": "exibirTextoCompleto",
        "idProcesso": "div-id",
        "criterio": criterio_enviado,
    }


@pytest.mark.parametrize(
    "corpo",
    [
        pytest.param(load_sample("tjpr", "cjsg/pagina_intranet.html"), id="pagina-do-portal"),
        pytest.param("", id="vazia"),
        pytest.param("<div>javax.servlet.ServletException</div>", id="fragmento-html"),
    ],
)
def test_cjsg_parse_recusa_resposta_que_nao_e_a_ementa(mocker, corpo):
    """A página do portal (menu da intranet) ou a resposta vazia não viram ementa.

    ``pagina_intranet.html`` é o que ``pesquisa.do?actionType=exibirTextoCompleto``
    devolvia no lugar da ementa; ``visualizarDecisao.do`` responde vazio a id
    desconhecido. O texto da ementa só traz o ``<span>`` do destaque; outra
    marcação também é recusada. A linha fica truncada e ganha o aviso de erro.
    """
    request_fn = mocker.Mock(return_value=SimpleNamespace(text=corpo))

    result = cjsg_parse(
        [PAGINA_COM_BORDAS],
        criterio="dano moral",
        buscar_ementa=buscador_de_ementa(request_fn),
    )

    assert result["ementa"].loc[1].startswith(f"{TRUNCATED_WITH_ID}\n[Erro ao buscar ementa completa: ")
    assert "não trouxe o texto da ementa" in result["ementa"].loc[1]
    assert "Intranet" not in result["ementa"].loc[1]
    assert "ServletException" not in result["ementa"].loc[1]


def test_cjsg_parse_keeps_truncated_ementa_after_row_request_error(mocker):
    request_fn = mocker.Mock(side_effect=requests.RequestException("indisponível"))

    result = cjsg_parse(
        [PAGINA_COM_BORDAS],
        criterio="dano moral",
        buscar_ementa=buscador_de_ementa(request_fn),
    )

    assert result.loc[1, "ementa"] == (
        f"{TRUNCATED_WITH_ID}\n"
        "[Erro ao buscar ementa completa: indisponível]"
    )
    assert result.loc[2, "ementa"] == "Ementa sem metadados."
    assert result.loc[3, "ementa"] == TRUNCATED_WITHOUT_INPUT
    assert result.loc[4, "ementa"] == TRUNCATED_WITHOUT_VALUE
    request_fn.assert_called_once()


def test_cjsg_parse_erro_do_raspador_na_ementa_completa_fica_na_linha(mocker):
    """Pela matriz de falhas, o erro do raspador é falha da linha: a ementa fica truncada, com o aviso."""
    request_fn = mocker.Mock(side_effect=AttributeError("contrato inválido"))

    result = cjsg_parse(
        [PAGINA_COM_BORDAS],
        criterio="dano moral",
        buscar_ementa=buscador_de_ementa(request_fn),
    )

    assert result.loc[1, "ementa"] == f"{TRUNCATED_WITH_ID}\n[Erro ao buscar ementa completa: contrato inválido]"


@pytest.mark.parametrize(
    "erro",
    [
        pytest.param(ImportError("extra"), id="propaga"),
        pytest.param(BotChallengeBlockedError("TJPR", "https://portal", bot_manager="Akamai"), id="encerra"),
    ],
)
def test_cjsg_parse_falha_que_nao_e_da_linha_sobe(mocker, erro):
    request_fn = mocker.Mock(side_effect=erro)

    with pytest.raises(type(erro)):
        cjsg_parse(
            [PAGINA_COM_BORDAS],
            criterio="dano moral",
            buscar_ementa=buscador_de_ementa(request_fn),
        )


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
