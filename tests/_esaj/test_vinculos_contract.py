"""Contratos offline do ``vinculos`` da família eSAJ (TJSP, TJAC, TJAL, TJAM, TJCE e TJMS).

A busca de cada CNJ responde com um sample da página do processo, que já traz os vínculos: nenhum pedido a mais. O
TJSP consulta também o 2º grau, que aqui não tem o número; o que ele acrescenta está em
``tests/tjsp/test_vinculos_contract.py``.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.schemas import OutputVinculos
from juscraper.utils.vinculos import linhas_do_processo, tipo_da_classe
from tests._esaj._cpopg_familia_contract import (
    CNJS,
    base_url,
    registrar_busca,
    rotas_da_busca,
    trocar_o_recaptcha,
)
from tests._helpers import linhas_com_none, load_sample, load_sample_bytes, rotas_enviadas
from tests.fixtures.capture._esaj_cpopg import cnj_ficticio
from tests.tjsp._cposg_contract import registrar_busca_do_cposg

pytestmark = pytest.mark.usefixtures("pausas")

COM_CUMPRIMENTOS = "1000149-71.2024.8.26.0346"
EXECUCAO_PENAL = "0007133-09.2019.8.26.0041"
CUMPRIMENTO = "0000564-95.2025.8.26.0068"
EMBARGOS_A_EXECUCAO = "1001774-51.2020.8.26.0615"
SEM_INCIDENTES = "1009367-76.2017.8.26.0344"
INCIDENTES = "Incidentes, ações incidentais, recursos e execuções de sentenças"
DO_OUTRO = ["sentido", "tipo", "processo_vinculado", "id_vinculado", "classe", "relacao", "data"]


@pytest.fixture(autouse=True)
def _recaptcha_falso(mocker):
    trocar_o_recaptcha(mocker)


def _linhas(tabela: pd.DataFrame, colunas: list[str]) -> list[list]:
    """As linhas de ``tabela``, com ``None`` na célula vazia."""
    return [list(linha.values()) for linha in linhas_com_none(tabela[colunas])]


def _vinculos(sigla: str, cnj: str, sample: str, tmp_path, corpo: str | None = None) -> pd.DataFrame:
    """As linhas do 1º grau do ``vinculos`` de um CNJ cuja busca responde com ``sample`` ou com ``corpo``."""
    registrar_busca(sigla, cnj, f"cpopg/{sample}", corpo=corpo)
    if sigla == "tjsp":
        _fora_do_segundo_grau(cnj)
    return _do_primeiro_grau(jus.scraper(sigla, download_path=str(tmp_path)).vinculos(cnj))


def _fora_do_segundo_grau(cnj: str) -> None:
    registrar_busca_do_cposg(cnj, load_sample_bytes("tjsp", "cposg/search_sem_informacoes.html"))


def _do_primeiro_grau(tabela: pd.DataFrame) -> pd.DataFrame:
    return tabela[tabela["fonte"] == "cpopg"].reset_index(drop=True)


@responses.activate
def test_principal_aponta_os_cumprimentos_sem_pedido_a_mais(tmp_path):
    df = _vinculos("tjsp", COM_CUMPRIMENTOS, "search.html", tmp_path)

    assert list(df.columns) == list(OutputVinculos.model_fields)
    assert _linhas(df, ["id_cnj", "tribunal", "fonte", "situacao", "motivo_falha"]) == [
        [COM_CUMPRIMENTOS, "TJSP", "cpopg", "vinculado", None]
    ] * 2
    assert set(map(tuple, _linhas(df, ["sentido", "tipo", "classe", "relacao"]))) == {
        ("derivado", "cumprimento", "Cumprimento de sentença", INCIDENTES)
    }
    assert _linhas(df, ["processo_vinculado", "id_vinculado", "data"]) == [
        ["0000586-95.2025.8.26.0346", "9M0002NDZ0000", date(2025, 7, 14)],
        ["0000788-72.2025.8.26.0346", "9M0002THU0000", date(2025, 9, 9)],
    ]
    assert rotas_enviadas() == ["search.do", "open.do", "search.do"]
    assert not list(tmp_path.rglob("*.html"))


@responses.activate
def test_cumprimento_volta_ao_principal(tmp_path):
    df = _vinculos("tjsp", CUMPRIMENTO, "show_incidente.html", tmp_path)

    assert df["situacao"].tolist() == ["vinculado"]
    assert _linhas(df, DO_OUTRO) == [
        ["principal", "outro", "1013762-56.2023.8.26.0068", "1W001CGQR0000", None, "Processo principal", None]
    ]


@responses.activate
def test_apensado_ao_se_soma_ao_principal_quando_e_outro_processo(tmp_path):
    """O cabeçalho repete o processo em "Processo principal" e "Apensado ao"; o repetido sai uma vez."""
    corpo = load_sample("tjsp", "cpopg/show_incidente.html")
    principal = '<a class="processoPrinc" href="/cpopg/show.do?processo.foro=68&processo.codigo=1W001CGQR0000">'
    mesmo = principal.replace("processoPrinc", "processoPaiApenso") + "1013762-56.2023.8.26.0068</a>"
    outro = mesmo.replace("1W001CGQR0000", "1W00OUTRO0000").replace("1013762-56.2023.8.26.0068", SEM_INCIDENTES)
    assert principal in corpo

    df = _vinculos("tjsp", CUMPRIMENTO, "", tmp_path, corpo.replace(principal, mesmo + outro + principal))

    assert _linhas(df, ["sentido", "processo_vinculado", "id_vinculado", "relacao"]) == [
        ["principal", "1013762-56.2023.8.26.0068", "1W001CGQR0000", "Processo principal"],
        ["relacionado", SEM_INCIDENTES, "1W00OUTRO0000", "Apensado ao"],
    ]


@responses.activate
def test_pagina_do_incidente_numerado_nao_liga_o_processo_a_ele_mesmo(tmp_path):
    """O cabeçalho do incidente de mesmo CNJ leva ao processo pedido, que os apensos também listam."""
    corpo = load_sample("tjsp", "cpopg/show_execucao.html").replace("<body", (
        '<a class="processoPrinc" href="/cpopg/show.do?processo.codigo=150003YWW0000">' + EXECUCAO_PENAL + "</a><body"
    ), 1)

    df = _vinculos("tjsp", EXECUCAO_PENAL, "", tmp_path, corpo)

    assert "150003YWW0000" not in df["id_vinculado"].tolist()
    assert "150001RIT0001" in df["id_vinculado"].tolist()


@pytest.mark.parametrize(("pedido", "sentido"), [
    ("1013762-56.2023.8.26.0068", "derivado"),
    (cnj_ficticio(1, 2025, "26", "0001"), "relacionado"),
])
@responses.activate
def test_busca_que_so_traz_outro_numero_nao_responde_pelo_pedido(pedido, sentido, tmp_path):
    """O outro processo sai com o sentido que a página dele diz, ao lado do que não se sabe do pedido."""
    df = _vinculos("tjsp", pedido, "show_incidente.html", tmp_path)

    assert _linhas(df, ["situacao", "sentido", "processo_vinculado", "motivo_falha"]) == [
        ["vinculado", sentido, CUMPRIMENTO, None],
        ["nao_informado", None, None, None],
    ]


@responses.activate
def test_incidente_numerado_sai_so_com_o_codigo_e_o_apenso_ja_citado_nao_se_repete(tmp_path):
    """Os dois apensos da execução penal são os mesmos processos da seção dos incidentes, que diz o sentido."""
    df = _vinculos("tjsp", EXECUCAO_PENAL, "show_execucao.html", tmp_path)

    assert _linhas(df, DO_OUTRO) == [
        ["derivado", "outro", None, "150001RIT0001", "Progressão de Regime - 00001", INCIDENTES, date(2020, 10, 2)],
        [
            "derivado", "recurso", "0014804-44.2023.8.26.0041", "150003YWW0000", "Agravo de Execução Penal", INCIDENTES,
            date(2023, 8, 4),
        ],
        ["relacionado", "outro", "0001238-53.2018.8.26.0542", None, None, "Outros números", None],
    ]


@responses.activate
def test_apenso_que_a_secao_dos_incidentes_nao_cita_sai_relacionado(tmp_path):
    corpo = load_sample("tjsp", "cpopg/show_criminal.html")
    # A seção dos incidentes perde o título, e o mesmo processo só é citado nos apensos.
    corpo = corpo.replace("Incidentes, ações incidentais", "Outra seção", 1)

    df = _vinculos("tjsp", "1500176-41.2026.8.26.0535", "", tmp_path, corpo)

    assert _linhas(df, DO_OUTRO)[0] == [
        "relacionado", "outro", "0014641-92.2026.8.26.0224", "68001T08E0000", "Restituição de Coisas Apreendidas",
        "Apensos, Entranhados e Unificados", date(2026, 9, 9),
    ]


@responses.activate
def test_dependencia_nao_diz_qual_e_o_principal(tmp_path):
    df = _vinculos("tjsp", EMBARGOS_A_EXECUCAO, "show_sociedade_advogados.html", tmp_path)

    assert _linhas(df, ["sentido", "tipo", "processo_vinculado", "relacao"]) == [
        ["derivado", "cumprimento", "0000864-31.2026.8.26.0615", INCIDENTES],
        ["relacionado", "outro", "1501940-60.2019.8.26.0615", "Dependência"],
    ]


@pytest.mark.parametrize("sigla", sorted(CNJS))
@responses.activate
def test_sem_vinculo_e_o_que_a_pagina_declara(sigla, tmp_path):
    cnj = CNJS[sigla]

    df = _vinculos(sigla, cnj, "search.html", tmp_path)

    assert _linhas(df, list(df.columns)) == [[cnj, sigla.upper(), "cpopg", "sem_vinculo", *[None] * 8]]
    assert rotas_enviadas() == rotas_da_busca(sigla)


@pytest.mark.parametrize("titulo", ["Incidentes, ações incidentais", "Não há incidentes"], ids=["secao", "frase"])
@responses.activate
def test_sem_a_secao_ou_a_frase_nao_se_sabe(titulo, tmp_path):
    """A página que não traz a declaração não vira "não há"."""
    corpo = load_sample("tjsp", "cpopg/show_outros_assuntos.html")
    assert titulo in corpo

    df = _vinculos("tjsp", SEM_INCIDENTES, "", tmp_path, corpo.replace(titulo, "Outro texto"))

    assert _linhas(df, ["id_cnj", "situacao", "motivo_falha"]) == [[SEM_INCIDENTES, "nao_informado", None]]


@pytest.mark.parametrize(
    ("sigla", "cnj", "sample", "esperado"),
    [
        ("tjal", "0700717-44.2025.8.02.0072", "search_reu_preso.html", ["relacionado", "0807331-61.2026.8.02.0000"]),
        ("tjce", "0204008-70.2023.8.06.0298", "search_todas_as_partes.html", ["derivado", "0011914-03.2023.8.06.0167"]),
    ],
    ids=["tjal", "tjce"],
)
@responses.activate
def test_vinculos_fora_do_tjsp(sigla, cnj, sample, esperado, tmp_path):
    df = _vinculos(sigla, cnj, sample, tmp_path)

    assert _linhas(df, ["sentido", "processo_vinculado"]) == [esperado]


@responses.activate
def test_lote_traz_todo_numero_pedido_na_ordem_e_separa_a_falha(tmp_path):
    ausente = cnj_ficticio(9999999, 2024, "26", "0001")
    registrar_busca("tjsp", COM_CUMPRIMENTOS)
    registrar_busca("tjsp", ausente, "cpopg/search_sem_informacoes.html")
    registrar_busca("tjsp", SEM_INCIDENTES, "cpopg/show_outros_assuntos.html")
    for cnj in (COM_CUMPRIMENTOS, ausente, SEM_INCIDENTES):
        _fora_do_segundo_grau(cnj)
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "download"))
    pedidos: list = [ausente, "123", SEM_INCIDENTES, None, COM_CUMPRIMENTOS, SEM_INCIDENTES]

    with pytest.warns(UserWarning, match=rf"^TJSPScraper\.vinculos: .*{ausente}: nao_encontrado"):
        df = tjsp.vinculos(pedidos)
    with pytest.warns(UserWarning, match=r"^TJSPScraper\.vinculos: "):
        retomado = tjsp.vinculos(pedidos, retomada=tmp_path / "pasta")

    esperado = [
        [ausente, "nao_informado", "nao_encontrado"],
        ["123", "nao_informado", "entrada_invalida"],
        [SEM_INCIDENTES, "sem_vinculo", None],
        [None, "nao_informado", "entrada_invalida"],
        [COM_CUMPRIMENTOS, "vinculado", None],
        [COM_CUMPRIMENTOS, "vinculado", None],
    ]
    assert _linhas(_do_primeiro_grau(df), ["id_cnj", "situacao", "motivo_falha"]) == esperado
    assert _linhas(retomado, list(df.columns)) == _linhas(df, list(df.columns))


@responses.activate
def test_processo_com_senha_sai_nao_informado(tmp_path):
    cnj = cnj_ficticio(1, 2025, "06", "0001")
    responses.add(
        responses.GET, f"{base_url('tjce')}cpopg/show.do",
        body=load_sample_bytes("tjce", "cpopg/show_pede_senha.html"), content_type="text/html;charset=UTF-8",
    )

    with (
        pytest.warns(UserWarning, match=r"^TJCEScraper\.cpopg_download: a consulta pública pede a senha do processo"),
        pytest.warns(UserWarning, match=r"^TJCEScraper\.vinculos: "),
    ):
        df = _vinculos("tjce", cnj, "search_pede_senha.html", tmp_path)

    assert _linhas(df, ["id_cnj", "situacao", "motivo_falha"]) == [[cnj, "nao_informado", "nao_encontrado"]]


@responses.activate
def test_pagina_que_o_parser_recusa_nao_vira_sem_vinculo(tmp_path, mocker):
    mocker.patch("juscraper.courts._esaj.vinculos_parse.dados_da_pagina", side_effect=AttributeError("página mudou"))

    with pytest.warns(UserWarning, match=rf"^TJSPScraper\.vinculos: .*{SEM_INCIDENTES} \(cpopg\): resposta_inesperada"):
        df = _vinculos("tjsp", SEM_INCIDENTES, "show_outros_assuntos.html", tmp_path)

    assert _linhas(df, ["id_cnj", "situacao", "motivo_falha"]) == [
        [SEM_INCIDENTES, "nao_informado", "resposta_inesperada"]
    ]


@responses.activate
def test_busca_que_lista_outro_processo_o_traz_como_relacionado(tmp_path):
    """A busca do número pode listar também processos de outro CNJ, sem dizer o que os liga."""
    pedido, outro = "0011310-27.2015.8.26.0309", "0000743-03.2016.8.26.0502"
    registrar_busca("tjsp", pedido, "cpopg/search_lista.html")
    pagina = load_sample("tjsp", "cpopg/show_outros_assuntos.html")

    def responder(_pedido_http):
        # O primeiro ``show.do`` é o do número pedido; os demais, os do outro processo.
        numero = pedido if "show.do" not in rotas_enviadas() else outro
        return 200, {"Content-Type": "text/html;charset=UTF-8"}, pagina.replace(SEM_INCIDENTES, numero)

    responses.add_callback(responses.GET, f"{base_url('tjsp')}cpopg/show.do", callback=responder)

    _fora_do_segundo_grau(pedido)

    df = _do_primeiro_grau(jus.scraper("tjsp", download_path=str(tmp_path)).vinculos(pedido))

    assert set(map(tuple, _linhas(df, ["sentido", "processo_vinculado", "relacao"]))) == {
        ("relacionado", outro, "Resultado da busca pelo número")
    }
    assert df["id_vinculado"].notna().all()


def test_lote_vazio_nao_pede_nada(tmp_path):
    df = jus.scraper("tjsp", download_path=str(tmp_path)).vinculos([])

    assert df.empty
    assert list(df.columns) == list(OutputVinculos.model_fields)


@pytest.mark.parametrize(
    ("classe", "tipo"),
    [
        ("Cumprimento de Sentença contra a Fazenda Pública", "cumprimento"),
        ("Embargos de Declaração Cível - 50000", "recurso"),
        ("Agravo de Instrumento", "recurso"),
        ("Embargos de Retenção", "outro"),
        ("Embargos à Execução", "outro"),
        (None, "outro"),
    ],
)
def test_tipo_sai_so_da_classe(classe, tipo):
    assert tipo_da_classe(classe) == tipo


def test_citacao_com_codigo_completa_a_anterior_que_so_tinha_o_numero():
    """O processo da distribuição por dependência que a busca também lista sai numa linha, com a classe dele."""
    citado = {
        "sentido": "relacionado", "processo_vinculado": COM_CUMPRIMENTOS, "id_vinculado": None,
        "relacao": "Dependência",
    }
    listado = {**citado, "relacao": "Resultado da busca pelo número", "id_vinculado": "1", "classe": "Apelação Cível"}

    linhas = linhas_do_processo({"id_cnj": CUMPRIMENTO}, [citado, listado, listado], sem_vinculo=False)

    assert linhas == [
        {"id_cnj": CUMPRIMENTO, "situacao": "vinculado", "tipo": "recurso", **listado, "relacao": "Dependência"}
    ]
