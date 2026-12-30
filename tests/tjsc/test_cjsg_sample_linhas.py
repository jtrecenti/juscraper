"""TJSC: a linha inteira lida dos samples reais, o corpo da busca e o que o download repassa ao laço.

Escritos a partir dos sobreviventes do teste de mutação (``scripts/mutacao.py tj-sul-sudeste``): o parse não era
conferido na ``decisao``, nas quebras de linha da ementa nem na ordem das colunas, e o corpo da busca era montado
com o próprio ``build_cjsg_form_body`` nos matchers.
"""
import datetime

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts._eproc.enderecos import endereco_da_pagina
from juscraper.courts.tjsc.download import CONTROLADOR_URL, build_cjsg_form_body
from juscraper.courts.tjsc.parse import cjsg_parse_manager
from juscraper.courts.tjsc.schemas import InputCJSGTJSC
from tests._helpers import load_sample, trocar
from tests.tjsc._cjsg_contract import AJAX_URL, SEARCH_URL, _add_page

COLUNAS = [
    "processo", "classe", "orgao_julgador", "relator", "data_julgamento", "data_publicacao", "ementa", "uf",
    "decisao", "id_jurisprudencia", "tipo_documento", "instancia", "tipo_decisao",
]


def _html(nome: str) -> str:
    return load_sample("tjsc", f"cjsg/{nome}", encoding="latin-1")


def test_cjsg_parse_linha_inteira_do_sample():
    """A primeira decisão de ``results_normal_page_01.html``, coluna por coluna."""
    df = cjsg_parse_manager([_html("results_normal_page_01.html")])

    assert df.columns.tolist() == COLUNAS
    linha = df.iloc[0].to_dict()
    ementa, decisao = linha.pop("ementa"), linha.pop("decisao")
    assert linha == {
        "processo": "5006183-64.2024.8.24.0082",
        "classe": "RECURSO CÍVEL",
        "orgao_julgador": "1ª Turma Recursal",
        "relator": "Marcelo Pizolati",
        "data_julgamento": datetime.date(2026, 11, 13),
        "data_publicacao": datetime.date(2026, 11, 13),
        "uf": "SC",
        "id_jurisprudencia": "311794489839833339396464485527",
        "tipo_documento": "Acórdãos das Turmas Recursais",
        "instancia": "turma_recursal",
        "tipo_decisao": "acordao",
    }
    # A ementa guarda os parágrafos do portal (``white-space: pre-line``).
    assert ementa.startswith("DIREITO CIVIL. RECURSO INOMINADO. RESPONSABILIDADE CIVIL. ATAQUE DE CÃO. DANOS M")
    assert ementa.endswith("Câmara de Direito Civil, Rel. Monteiro Rocha, j. 10.04.2025.")
    assert ementa.count("\n") == 13
    # A DECISÃO vem do ``resValue completo``, e não do ``limitado``, recortado pelo portal.
    assert decisao.startswith("Vistos e relatados estes autos em que são partes as acima indicadas, 1ª Turma Re")
    assert decisao.endswith("ento que ficam fazendo parte integrante do presente julgado.")
    assert len(decisao) == 545


def test_ementa_sai_com_o_travessao_no_lugar_do_controle_c1():
    r"""O portal declara ISO-8859-1 e manda windows-1252: o travessão chegava como ``\x96``, invisível."""
    html = _html("dia_1900_sem_julgamento.html")
    assert "DECLARATÓRIOS \x96 OMISSÃO" in html

    ementas = cjsg_parse_manager([html])["ementa"].str.cat(sep="\n")

    assert "DECLARATÓRIOS – OMISSÃO" in ementas
    assert "\x96" not in ementas


def test_cjsg_parse_datas_do_dia_1900_saem_vazias():
    """Sample real: 01/01/1900 é como o portal grava a data que falta; as duas colunas saem vazias."""
    df = cjsg_parse_manager([_html("dia_1900_sem_julgamento.html")])

    assert df.columns.tolist() == [c for c in COLUNAS if c != "decisao"]
    assert df["data_julgamento"].isna().all()
    assert df["data_publicacao"].isna().all()
    assert df.iloc[0][["processo", "classe", "orgao_julgador", "relator", "uf"]].tolist() == [
        "2012.70.08.910001-0", "Embargos de Declaração", "7ª Turma de Recursos - Itajaí", "OSMAR MOHR", "SC",
    ]


def test_cjsg_parse_colunas_novas_no_fim_mesmo_quando_a_decisao_so_vem_depois():
    """A primeira página não traz DECISÃO, e a segunda, sim: a ordem das colunas não muda com os dados."""
    df = cjsg_parse_manager([_html("dia_1900_sem_julgamento.html"), _html("results_normal_page_01.html")])

    assert df.columns.tolist() == COLUNAS


def test_cjsg_parse_registro_so_com_processo_fica():
    """Sample com o rótulo EMENTA renomeado: o registro com processo e sem ementa continua na tabela."""
    html = _html("processo_sem_link.html")
    html = trocar(html, 'resLabel">\n                                    EMENTA', 'resLabel">\n OUTRO')

    df = cjsg_parse_manager([html])

    assert df["processo"].tolist() == ["0000.14.36.787202-3"]
    assert "ementa" not in df.columns


@pytest.mark.parametrize(
    ("antes", "depois", "coluna", "descricao"),
    [
        pytest.param("0000.14.36.787202-3/TJSC", "sem número", "processo", "número de processo", id="sem_processo"),
        pytest.param("422070 - Recurso Administrativo", "", "classe", "classe", id="sem_classe"),
    ],
)
def test_cjsg_parse_aviso_diz_a_coluna_que_fica_vazia(antes, depois, coluna, descricao):
    html = trocar(_html("processo_sem_link.html"), antes, depois)

    with pytest.warns(UserWarning, match=r"^TJSC cjsg: 1 registro") as avisos:
        cjsg_parse_manager([html])

    assert [str(aviso.message) for aviso in avisos] == [
        f"TJSC cjsg: 1 registro(s) sem {descricao} reconhecível; a coluna '{coluna}' fica vazia nessas linhas."
    ]


# --- corpo da busca ---


def test_corpo_da_busca_literal():
    assert build_cjsg_form_body(InputCJSGTJSC(pesquisa="dano moral"), page=3) == {
        "txtPesquisa": "dano moral",
        "rdoCampo": "E",
        "txtProcesso": "",
        "dtDecisaoInicio": "",
        "dtDecisaoFim": "",
        "dtPublicacaoInicio": "",
        "dtPublicacaoFim": "",
        "hdnPaginaAtual": "3",
        "selTamanhoPagina": "10",
    }
    assert build_cjsg_form_body(InputCJSGTJSC(pesquisa="dano moral"))["hdnPaginaAtual"] == "1"


# --- download ---


@responses.activate
def test_cjsg_redirecionamento_300_tambem_falha_e_diz_o_destino(mocker):
    mocker.patch("time.sleep")
    responses.add(
        responses.POST, endereco_da_pagina(CONTROLADOR_URL, 1), status=300, headers={"Location": "https://outro.tjsc.jus.br/busca"}
    )

    with pytest.raises(RuntimeError) as info:
        jus.scraper("tjsc").cjsg_download("direito", paginas=[1])

    assert str(info.value) == (
        "TJSC: busca redirecionada (HTTP 300) para 'https://outro.tjsc.jus.br/busca'; o portal mudou de endereço."
    )


@responses.activate
def test_cjsg_falha_na_pagina_2_le_a_1_e_nomeia_o_tribunal(mocker):
    mocker.patch("time.sleep")
    _add_page("direito", 1, "cjsg/results_normal_page_01.html")
    responses.add(responses.POST, AJAX_URL, body=requests.ConnectionError("queda"))

    with pytest.raises(ColetaParcialError, match=r"^TJSC: a página 2 falhou") as info:
        jus.scraper("tjsc").cjsg("direito", paginas=[1, 2])

    assert isinstance(info.value.resultado, pd.DataFrame)
    assert info.value.resultado["processo"].iloc[0] == "5006183-64.2024.8.24.0082"


@responses.activate
def test_cjsg_pagina_2_sem_documentos_diz_que_faltam_documentos(mocker):
    mocker.patch("time.sleep")
    _add_page("direito", 1, "cjsg/results_normal_page_01.html")
    responses.add(responses.POST, AJAX_URL, body=_html("pagina_alem_do_total.html").encode("latin-1"))

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjsc").cjsg("direito", paginas=[1, 2])

    causa = str(info.value.__cause__)
    assert causa.startswith("TJSC")
    assert "documentos" in causa


@responses.activate
def test_cjsg_com_retomada_grava_a_pasta(tmp_path):
    _add_page("direito", 1, "cjsg/results_normal_page_01.html")
    tjsc = jus.scraper("tjsc")

    df = tjsc.cjsg_parse(tjsc.cjsg_download("direito", paginas=1, retomada=tmp_path / "coleta"))

    assert list((tmp_path / "coleta").iterdir())
    assert df["processo"].iloc[0] == "5006183-64.2024.8.24.0082"
    assert responses.calls[0].request.url == SEARCH_URL
