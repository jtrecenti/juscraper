"""A consulta do eSAJ no tribunal que leva os processos para outro sistema: o ``nao_encontrado`` e a cópia parada.

O TJAC passa ao eproc, o TJAM, ao Projudi, o TJCE, ao PJe, e o TJSP, ao eproc. As páginas do TJAM são de processos já
levados: a movimentação mais nova é "Processo transferido para o PROJUDI". O TJAL e o TJMS não trocaram e não avisam.
"""
from __future__ import annotations

import re
import warnings
from datetime import date
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts._esaj.exceptions import ProcessoEmOutroSistemaWarning
from juscraper.courts._esaj.outro_sistema import avisar_copias_paradas, movimentacoes_do_cposg
from tests._esaj._cpopg_familia_contract import CNJS, registrar_busca
from tests._esaj._cposg_familia_contract import registrar_cposg, registrar_sem_cposg
from tests._helpers import classe_da_sigla
from tests.fixtures.capture._esaj_cpopg import cnj_ficticio

pytestmark = pytest.mark.usefixtures("pausas")

SISTEMAS = {"tjac": "eproc", "tjam": "Projudi", "tjce": "PJe", "tjsp": "eproc"}
CNJ = "0000001-11.2020.8.26.0100"


def _avisos(chamada) -> list[str]:
    """As mensagens de ``ProcessoEmOutroSistemaWarning`` que ``chamada`` emite."""
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        chamada()
    return [str(a.message) for a in registro if issubclass(a.category, ProcessoEmOutroSistemaWarning)]


def _registrar(sigla: str, metodo: str) -> str:
    if metodo == "cposg":
        return str(registrar_cposg(sigla))
    registrar_busca(sigla, CNJS[sigla])
    return str(CNJS[sigla])


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
@pytest.mark.parametrize("com_retomada", [False, True])
@responses.activate
def test_copia_parada_do_tjam_avisa_uma_vez(metodo, com_retomada, tmp_path):
    """Um aviso por chamada, com o número pedido e o dia da mudança."""
    cnj = _registrar("tjam", metodo)
    raspador = jus.scraper("tjam", download_path=str(tmp_path / "download"))
    retomada = tmp_path / "pasta" if com_retomada else None

    avisos = _avisos(lambda: getattr(raspador, metodo)(cnj, retomada=retomada))

    assert len(avisos) == 1
    # O número do 2º grau tem três autos, todos levados.
    assert avisos[0].startswith(f"TJAM: {3 if metodo == 'cposg' else 1} processo(s)")
    assert re.search(rf"\(Projudi\): {re.escape(cnj)} \(cd_processo \w+\) em \d", avisos[0])


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
@responses.activate
def test_leitura_da_pasta_baixada_tambem_avisa(metodo, tmp_path):
    """O download não lê as movimentações: quem usa as duas etapas recebe o aviso na leitura."""
    cnj = _registrar("tjam", metodo)
    raspador = jus.scraper("tjam", download_path=str(tmp_path))

    assert _avisos(lambda: getattr(raspador, f"{metodo}_download")(cnj)) == []
    assert len(_avisos(lambda: getattr(raspador, f"{metodo}_parse")(tmp_path))) == 1


@pytest.mark.parametrize(
    ("sigla", "titulo", "descricao"),
    [
        ("tjce", "Migração SAJ PJe", "Migrado para o PJe"),
        ("tjsp", "Remetidos os autos em razão de migração para outro sistema", "Ficam as partes cientificadas"),
    ],
)
@pytest.mark.parametrize("copias", [1, 2])
@responses.activate
def test_linha_da_mudanca_na_pagina_do_tribunal_avisa(sigla, titulo, descricao, copias, tmp_path):
    """A frase vem no título da movimentação, como nas páginas dos dois tribunais em 27/12/2026.

    A linha é a delas, posta numa página sem a mudança. Os arquivos estão fora da pasta do download: o número sai da
    página, e não do nome da pasta.
    """
    cnj = _registrar("tjce", "cpopg")
    jus.scraper("tjce", download_path=str(tmp_path / "download")).cpopg_download(cnj)
    [baixado] = (tmp_path / "download").rglob("*.html")
    linha = (
        '<tr class="fundoClaro containerMovimentacao"><td class="dataMovimentacao"> 13/11/2023 </td><td></td>'
        f'<td class="descricaoMovimentacao"> {titulo} <br /><span style="font-style: italic;"> {descricao} </span>'
        "</td></tr>"
    )
    pagina = re.sub(r'(<tbody[^>]*id="tabelaTodasMovimentacoes"[^>]*>)', rf"\1{linha}", baixado.read_text("utf-8"))
    pasta = tmp_path / "renomeados"
    pasta.mkdir()
    for n in range(copias):
        numero = cnj_ficticio(n + 1, 2020, cnj[18:20], "0001")
        (pasta / f"copia{n}.html").write_text(pagina.replace(cnj, numero), "utf-8")

    avisos = _avisos(lambda: jus.scraper(sigla).cpopg_parse(pasta))

    assert len(avisos) == 1
    assert f"{sigla.upper()}: {copias} processo(s)" in avisos[0]
    assert cnj_ficticio(1, 2020, cnj[18:20], '0001') in avisos[0]
    assert "em 13/11/2023" in avisos[0]


def test_numero_que_falta_em_algumas_linhas_sai_do_processo():
    """A coluna que mistura texto e ``None`` traz ``NaN`` no lugar do ``None``."""
    movimentacao = {"movimento": "Processo transferido para o PROJUDI", "data": date(2025, 1, 1)}
    tabela = pd.DataFrame({"id_cnj": ["1", None], "processo": ["1", "2"], "movimentacoes": [[movimentacao]] * 2})

    assert [autos for autos, _, _ in movimentacoes_do_cposg(tabela)] == ["1", "2"]


def test_so_os_autos_que_mudaram_saem_no_aviso():
    """Um número com dois recursos: um foi para o outro sistema, e o outro segue no eSAJ."""
    levado = {"movimento": "Processo transferido para o PROJUDI", "data": date(2025, 1, 1)}
    parado = {"movimento": "Conclusos ao Relator", "data": date(2026, 1, 1)}
    tabela = pd.DataFrame({
        "id_cnj": [CNJ, CNJ], "cd_processo": ["LEVADO", "ATIVO"], "movimentacoes": [[levado], [parado]],
    })
    outro = classe_da_sigla("tjam").OUTRO_SISTEMA

    [aviso] = _avisos(lambda: avisar_copias_paradas(movimentacoes_do_cposg(tabela), outro, "TJAM"))

    assert aviso.startswith("TJAM: 1 processo(s)")
    assert f"{CNJ} (cd_processo LEVADO) em 01/01/2025." in aviso
    assert "ATIVO" not in aviso


@pytest.mark.parametrize("sigla", ["tjac", "tjal", "tjce"])
@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
@responses.activate
def test_processo_que_ficou_no_esaj_nao_avisa(sigla, metodo, tmp_path):
    cnj = _registrar(sigla, metodo)
    raspador = jus.scraper(sigla, download_path=str(tmp_path))

    assert _avisos(lambda: getattr(raspador, metodo)(cnj)) == []


@pytest.mark.parametrize(
    ("sigla", "movimento"),
    [
        ("tjce", "Migração SAJ PJe"),
        ("tjsp", "Remetidos os autos em razão de migração para outro sistema"),
    ],
)
def test_mudanca_que_nao_e_a_ultima_movimentacao_avisa(sigla, movimento):
    """No TJSP, a publicação da remessa no diário vem depois dela."""
    movimentacoes = [
        (CNJ, "Certidão de Publicação Expedida", date(2026, 4, 8)),
        (CNJ, movimento, date(2026, 4, 7)),
        (CNJ, "Conclusos para Decisão", date(2026, 4, 6)),
    ]

    avisos = _avisos(
        lambda: avisar_copias_paradas(movimentacoes, classe_da_sigla(sigla).OUTRO_SISTEMA, sigla.upper())
    )

    assert len(avisos) == 1
    assert f"{CNJ} em 07/04/2026" in avisos[0]


@pytest.mark.parametrize("sigla", [*SISTEMAS, "tjal", "tjms"])
@pytest.mark.parametrize(
    "movimento", ["Remetidos os Autos para Outro Foro", "Proferido despacho: migrem-se os autos ao PJe", None],
)
def test_outra_remessa_nao_e_mudanca_de_sistema(sigla, movimento):
    movimentacoes = [(CNJ, movimento, date(2026, 4, 7))]

    assert _avisos(
        lambda: avisar_copias_paradas(movimentacoes, classe_da_sigla(sigla).OUTRO_SISTEMA, sigla.upper())
    ) == []


def test_muitos_processos_saem_num_aviso_curto_e_data_ausente_nao_derruba():
    movimentacoes: list[tuple[str, str, Any]] = [
        (f"processo {n}", "Processo transferido para o PROJUDI", pd.NaT) for n in range(7)
    ]

    avisos = _avisos(lambda: avisar_copias_paradas(movimentacoes, classe_da_sigla("tjam").OUTRO_SISTEMA, "TJAM"))

    assert len(avisos) == 1
    assert "TJAM: 7 processo(s)" in avisos[0]
    assert "processo 4 e mais 2." in avisos[0]


@pytest.mark.parametrize("sigla", ["tjac", "tjal", "tjam", "tjce", "tjms"])
@pytest.mark.parametrize("com_retomada", [False, True])
@responses.activate
def test_nao_encontrado_diz_o_outro_sistema(sigla, com_retomada, tmp_path):
    """O aviso do número ausente fala do sistema novo onde há um, e só ali."""
    cnj = cnj_ficticio(9999999, 2024, CNJS[sigla][18:20], "0001")
    registrar_sem_cposg(sigla, cnj)
    raspador = jus.scraper(sigla, download_path=str(tmp_path / "download"))

    with pytest.warns(UserWarning, match="nao_encontrado") as registro:
        raspador.cposg(cnj, retomada=tmp_path / "pasta" if com_retomada else None)

    mensagem = str(registro[0].message)
    assert "segredo de justiça" in mensagem
    if sigla in SISTEMAS:
        assert f"correr no {SISTEMAS[sigla]}, outro sistema do tribunal" in mensagem
    else:
        assert "outro sistema" not in mensagem


@responses.activate
def test_nao_encontrado_do_cpopg_e_dos_vinculos_diz_o_outro_sistema(tmp_path):
    cnj = cnj_ficticio(9999999, 2024, CNJS["tjam"][18:20], "0001")
    registrar_busca("tjam", cnj, "cpopg/search_sem_informacoes.html")
    registrar_sem_cposg("tjam", cnj)
    raspador = jus.scraper("tjam", download_path=str(tmp_path))

    for metodo in ("cpopg", "cpopg_download", "cposg_download", "vinculos"):
        with pytest.warns(UserWarning, match=rf"{metodo}: .*correr no Projudi"):
            getattr(raspador, metodo)(cnj)


@responses.activate
def test_nao_encontrado_do_acordao_por_processo_diz_o_outro_sistema(tmp_path):
    cnj = cnj_ficticio(9999999, 2024, CNJS["tjam"][18:20], "0001")
    registrar_sem_cposg("tjam", cnj)
    tabela = pd.DataFrame({"processo": [cnj], "data_julgamento": [date(2026, 1, 5)]})

    with pytest.warns(UserWarning, match="correr no Projudi"):
        jus.scraper("tjam").baixar_acordaos_por_processo(tabela, diretorio=tmp_path)
