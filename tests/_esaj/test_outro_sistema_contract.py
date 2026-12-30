"""A consulta do eSAJ no tribunal que leva os processos para outro sistema: o ``nao_encontrado`` e a cópia parada.

O TJAC passa ao eproc, o TJAM, ao Projudi, o TJCE, ao PJe, e o TJSP, ao eproc. As páginas do TJAM são de processos já
levados: a movimentação mais nova é "Processo transferido para o PROJUDI". O TJAL e o TJMS não trocaram e não avisam.
"""
from __future__ import annotations

import re
import shutil
import warnings
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts._esaj.exceptions import ProcessoEmOutroSistemaWarning
from juscraper.courts._esaj.outro_sistema import avisar_copias_paradas, marcar_copias, movimentacoes_do_cposg
from juscraper.utils.pagination import tabela_da_retomada
from tests._esaj._cpopg_familia_contract import CNJS, registrar_busca
from tests._esaj._cposg_familia_contract import registrar_cposg, registrar_sem_cposg, url_cposg
from tests._helpers import caminho_do_sample, classe_da_sigla, registrar_rota_acordao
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


def _tabela(*autos: tuple[str | None, str | None, list[tuple[str | None, Any]] | None]) -> pd.DataFrame:
    """A tabela do ``cposg`` com o ``id_cnj``, o ``cd_processo`` e as movimentações (título e data) de cada autos."""
    return pd.DataFrame({
        "id_cnj": [cnj for cnj, _, _ in autos],
        "processo": [f"processo {n}" for n in range(len(autos))],
        "cd_processo": [codigo for _, codigo, _ in autos],
        "movimentacoes": [
            None if lista is None else [{"movimento": titulo, "data": data} for titulo, data in lista]
            for _, _, lista in autos
        ],
    })


def _marcar(tabela: pd.DataFrame, sigla: str) -> list[str]:
    """Preenche ``outro_sistema`` na ``tabela`` e devolve os avisos."""
    outro = classe_da_sigla(sigla).OUTRO_SISTEMA
    levados = marcar_copias(tabela, movimentacoes_do_cposg(tabela), outro)
    return _avisos(lambda: avisar_copias_paradas(tabela, levados, outro, sigla.upper()))


LEVADO_DO_TJAM = ("Processo transferido para o PROJUDI", date(2025, 1, 1))


def test_numero_que_falta_em_algumas_linhas_sai_do_processo():
    """A coluna que mistura texto e ``None`` traz ``NaN`` no lugar do ``None``."""
    [aviso] = _marcar(_tabela((CNJ, None, [LEVADO_DO_TJAM]), (None, None, [LEVADO_DO_TJAM])), "tjam")

    assert f"{CNJ} em 01/01/2025" in aviso
    assert "processo 1 em 01/01/2025" in aviso


@pytest.mark.parametrize("codigos", [("LEVADO", "ATIVO"), (None, None)])
def test_so_os_autos_que_mudaram_saem_marcados_e_no_aviso(codigos):
    """Um número com dois recursos: um foi para o outro sistema, e o outro segue no eSAJ.

    Vale também na pasta de ``retomada`` antiga, sem o ``cd_processo`` que distingue as linhas.
    """
    tabela = _tabela(
        (CNJ, codigos[0], [LEVADO_DO_TJAM]),
        (CNJ, codigos[1], [("Conclusos ao Relator", date(2026, 1, 1))]),
        (CNJ, None, None),
    )

    [aviso] = _marcar(tabela, "tjam")

    assert tabela["outro_sistema"].tolist() == ["Projudi", None, None]
    assert aviso.startswith("TJAM: 1 processo(s)")
    if codigos[0]:
        assert f"{CNJ} (cd_processo LEVADO) em 01/01/2025." in aviso
    assert "ATIVO" not in aviso


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
@pytest.mark.parametrize("com_retomada", [False, True])
@responses.activate
def test_coluna_marca_a_copia_parada_e_nao_a_linha_de_falha(metodo, com_retomada, tmp_path):
    cnj = _registrar("tjam", metodo)
    raspador = jus.scraper("tjam", download_path=str(tmp_path / "download"))
    retomada = tmp_path / "pasta" if com_retomada else None

    with pytest.warns(UserWarning, match="entrada_invalida"):
        saida = getattr(raspador, metodo)([cnj, "123"], retomada=retomada)

    tabela = saida["basicos"] if metodo == "cpopg" else saida
    falhou = tabela["motivo_falha"].notna()
    assert falhou.sum() == 1
    assert set(tabela.loc[~falhou, "outro_sistema"]) == {"Projudi"}
    assert tabela.loc[falhou, "outro_sistema"].isna().all()


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
@responses.activate
def test_pasta_da_retomada_guarda_a_marca(metodo, tmp_path):
    """O ``.resultado`` da coleta que para no meio sai da pasta como foi gravado, sem passar pelo ``*_parse``."""
    cnj = _registrar("tjam", metodo)
    raspador = jus.scraper("tjam", download_path=str(tmp_path / "download"))

    pasta = getattr(raspador, f"{metodo}_download")(cnj, retomada=tmp_path / "pasta")

    gravada = tabela_da_retomada(pasta, lambda _: pd.DataFrame(), tribunal="TJAM", metodo=metodo)
    assert set(gravada["outro_sistema"]) == {"Projudi"}


@pytest.mark.parametrize("sigla", ["tjac", "tjal", "tjce"])
@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
@responses.activate
def test_processo_que_ficou_no_esaj_nao_avisa(sigla, metodo, tmp_path):
    cnj = _registrar(sigla, metodo)
    raspador = jus.scraper(sigla, download_path=str(tmp_path))

    with warnings.catch_warnings():
        warnings.simplefilter("error", ProcessoEmOutroSistemaWarning)
        saida = getattr(raspador, metodo)(cnj)

    tabela = saida["basicos"] if metodo == "cpopg" else saida
    assert tabela["outro_sistema"].isna().all()


@pytest.mark.parametrize(
    ("sigla", "movimento"),
    [
        ("tjce", "Migração SAJ PJe"),
        ("tjsp", "Remetidos os autos em razão de migração para outro sistema"),
    ],
)
def test_mudanca_que_nao_e_a_ultima_movimentacao_avisa(sigla, movimento):
    """No TJSP, a publicação da remessa no diário vem depois dela."""
    tabela = _tabela((CNJ, None, [
        ("Certidão de Publicação Expedida", date(2026, 4, 8)),
        (movimento, date(2026, 4, 7)),
        ("Conclusos para Decisão", date(2026, 4, 6)),
    ]))

    avisos = _marcar(tabela, sigla)

    assert tabela["outro_sistema"].tolist() == [SISTEMAS[sigla]]

    assert len(avisos) == 1
    assert f"{CNJ} em 07/04/2026" in avisos[0]


@pytest.mark.parametrize("sigla", [*SISTEMAS, "tjal", "tjms"])
@pytest.mark.parametrize(
    "movimento", ["Remetidos os Autos para Outro Foro", "Proferido despacho: migrem-se os autos ao PJe", None],
)
def test_outra_remessa_nao_e_mudanca_de_sistema(sigla, movimento):
    tabela = _tabela((CNJ, None, [(movimento, date(2026, 4, 7))]))

    assert _marcar(tabela, sigla) == []
    assert tabela["outro_sistema"].tolist() == [None]


def test_muitos_processos_saem_num_aviso_curto_e_data_ausente_nao_derruba():
    sem_data: list[tuple[str | None, Any]] = [(LEVADO_DO_TJAM[0], pd.NaT)]

    avisos = _marcar(_tabela(*((None, None, sem_data) for _ in range(7))), "tjam")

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


def _acordaos_por_processo(raspador, *linhas: tuple[str, str], pasta: Path) -> tuple[list[str], pd.DataFrame]:
    """Os avisos de outro sistema e a saída do lote com o número e a data de julgamento de cada linha."""
    tabela = pd.DataFrame(linhas, columns=["processo", "data_julgamento"])
    saidas: list[pd.DataFrame] = []
    avisos = _avisos(lambda: saidas.append(raspador.baixar_acordaos_por_processo(tabela, diretorio=pasta)))
    return avisos, saidas[0]


@responses.activate
def test_sem_acordao_do_processo_levado_avisa_uma_vez_por_lote(tmp_path):
    """Duas linhas do mesmo processo, julgadas depois da mudança: o acórdão saiu no Projudi."""
    cnj = registrar_cposg("tjam")

    avisos, saida = _acordaos_por_processo(
        jus.scraper("tjam"), (cnj, "01/12/2025"), (cnj, "01/01/2026"), pasta=tmp_path,
    )

    assert saida["motivo_falha"].tolist() == ["sem_acordao", "sem_acordao"]
    [aviso] = avisos
    assert aviso.startswith("TJAM baixar_acordaos_por_processo: 1 processo(s) com linha sem_acordao")
    # O número tem três autos, todos levados, em dias diferentes.
    autos = re.findall(r"cd_processo (\w+) em (\d\d/\d\d/2025)", aviso)
    assert [codigo for codigo, _ in autos] == ["P00008GJO0000", "P00009K2Y0000", "P0000A5F40000"]
    assert len({dia for _, dia in autos}) > 1
    assert f"(Projudi): {cnj} (cd_processo " in aviso


@responses.activate
def test_acordao_achado_no_processo_levado_nao_avisa(tmp_path):
    raspador = jus.scraper("tjam")
    registrar_rota_acordao("tjam", "modal_incidentes", raspador.BASE_URL, raspador.CPOSG_PATH)

    avisos, saida = _acordaos_por_processo(raspador, ("0627605-27.2013.8.04.0001", "26/05/2025"), pasta=tmp_path)

    assert saida["motivo_falha"].tolist() == [None]
    assert avisos == []


@pytest.mark.parametrize("levado", [False, True])
@responses.activate
def test_sem_acordao_do_tjsp_so_avisa_com_a_frase_da_mudanca(levado, tmp_path):
    """As movimentações do TJSP vêm à parte, e a leitura para na primeira página, toda anterior ao julgamento.

    A linha da mudança é a do 1º grau, sem documento, posta na página do 2º: a do 2º não foi vista.
    """
    raspador = jus.scraper("tjsp")
    cnj = "1502870-48.2020.8.26.0161"
    pasta = tmp_path / "tjsp/samples/acordao/modal_incidentes"
    shutil.copytree(caminho_do_sample("tjsp", "acordao/modal_incidentes"), pasta)
    pagina = pasta / "movimentacoes_RI009HVDD0000_0.html"
    linha = (
        '<tr class="movimentacaoProcesso"><td class="dataMovimentacaoProcesso">07/04/2027</td><td></td>'
        '<td class="descricaoMovimentacaoProcesso"> Remetidos os autos em razão de migração para outro sistema <br/>'
        "<span> Ficam as partes cientificadas </span></td></tr>"
    )
    if levado:
        html = pagina.read_text("utf-8")
        pagina.write_text(re.sub(r"(?=<tr\b[^>]*movimentacaoProcesso)", linha, html, count=1), "utf-8")
    registrar_rota_acordao("tjsp", "modal_incidentes", raspador.BASE_URL, raspador.CPOSG_PATH, samples=tmp_path)

    avisos, saida = _acordaos_por_processo(raspador, (cnj, "01/05/2027"), pasta=tmp_path / "pdfs")

    assert saida["motivo_falha"].tolist() == ["sem_acordao"]
    assert len(avisos) == int(levado)
    if levado:
        assert f"(eproc): {cnj} (cd_processo RI009HVDD0000 em 07/04/2027)." in avisos[0]


@responses.activate
def test_lote_interrompido_avisa_o_que_ja_consultou(tmp_path):
    """A retomada não consulta de novo a linha ``sem_acordao``: sem o aviso agora, ele não sairia nunca."""
    cnj = registrar_cposg("tjam")
    responses.add_callback(
        responses.GET, f"{url_cposg('tjam')}search.do", callback=_interromper,
        match=[query_param_matcher({"dePesquisaNuUnificado": CNJS["tjam"]}, strict_match=False)],
    )
    tabela = pd.DataFrame({"processo": [cnj, CNJS["tjam"]], "data_julgamento": ["01/01/2026"] * 2})
    baixar = jus.scraper("tjam").baixar_acordaos_por_processo

    with pytest.warns(ProcessoEmOutroSistemaWarning, match=re.escape(cnj)), pytest.raises(KeyboardInterrupt):
        baixar(tabela, diretorio=tmp_path, retomada=tmp_path / "pasta")


def _interromper(_pedido):
    raise KeyboardInterrupt
