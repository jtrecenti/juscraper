"""Contratos offline do ``TRF1Scraper.cpopg`` (API JSON da consulta pública).

A camada HTTP é simulada com ``responses`` a partir dos samples gravados por
``tests/fixtures/capture/trf1.py``. Os matchers conferem a raiz da API do
TRF1, o número buscado e o parâmetro ``page`` de cada página. O fluxo é o da
família :mod:`juscraper.courts._pje_api`, coberto em detalhe pelos contratos
do TRF3; aqui ficam a ligação do TRF1 (raiz, ausência de ``x-pagina-origem``,
perfis HTTP) e o formato das colunas com respostas reais do TRF1.
"""
from __future__ import annotations

import errno
import itertools
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses
from responses import matchers

import juscraper as jus
from juscraper.courts._pje_api.download import RECURSOS_PAGINADOS, busca_url, documento_download_url
from juscraper.courts._pje_api.parse import COLUNAS_DETALHE, tabela_de_processos
from juscraper.courts.trf1.client import API_URL_1G, APLICACAO_1G, TRF1Scraper
from juscraper.courts.trf1.schemas import OutputCpopgTRF1
from tests import _pje_api
from tests._helpers import assert_unknown_kwarg_raises, load_sample_bytes, params_enviados, urls_enviadas

SAMPLES = Path(__file__).parent / "samples" / "cpopg"
CNJ_PAGINADO = "10030632720234013304"
CNJ_NORMAL = "10088283520214013502"
CNJ_SEM_RESULTADO = "00000000020994010000"


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    """Zera as esperas de paginação e de backoff do retry."""
    mocker.patch("time.sleep")


def _carregar(nome: str) -> dict[str, Any]:
    return _pje_api.carregar(SAMPLES, nome)


def _registrar(cenario: str) -> None:
    """Registra busca, ``/dados`` e as páginas de cada recurso, sem ``x-pagina-origem``."""
    _pje_api.registrar_processo(APLICACAO_1G, SAMPLES, cenario)


def _itens(cenario: str, recurso: str) -> list[dict[str, Any]]:
    return _pje_api.itens_do_cenario(SAMPLES, cenario, recurso)


@responses.activate
def test_cpopg_paginado_traz_todas_as_paginas_e_colunas() -> None:
    """55 movimentações em 4 páginas viram uma lista só, com as colunas da família."""
    _registrar("paginado")
    df = jus.scraper("trf1", sleep_time=0).cpopg("1003063-27.2023.4.01.3304")

    assert len(df) == 1
    assert df.columns[0] == "id_cnj"
    assert df.columns[-1] == "motivo_falha"
    row = df.iloc[0]
    assert row["id_cnj"] == CNJ_PAGINADO
    assert row["motivo_falha"] is None
    assert row["processo"] == "1003063-27.2023.4.01.3304"
    assert row["classe"] == "PROCEDIMENTO DO JUIZADO ESPECIAL CÍVEL (436)"
    assert row["data_distribuicao"] == date(2023, 2, 23)
    assert row["jurisdicao"] == "Subseção Judiciária de Feira de Santana-BA"
    assert row["orgao_julgador_colegiado"] is None  # "" na API
    assert row["endereco_orgao"].startswith("Rua Turquia")

    assert len(row["movimentacoes"]) == 55 == len(_itens("paginado", "movimentacoes"))
    assert set(row["movimentacoes"][0]) == {"data", "data_hora", "descricao", "documento"}
    assert [p["nome"] for p in row["polo_ativo"]] == [i["nome"] for i in _itens("paginado", "poloAtivo")]
    assert row["outros_interessados"] == []
    doc = row["documentos"][0]
    assert doc == {
        "id": _itens("paginado", "documentos")[0]["id"],
        "data": date(2025, 4, 1),
        "data_hora": datetime.fromisoformat("2025-04-01T10:11:51"),
        "descricao": "DESPACHO (DESPACHO)",
        "binario": False,
    }
    OutputCpopgTRF1.model_validate(row.to_dict())
    assert all(url.startswith(API_URL_1G + "/v1/processos") for url in urls_enviadas())


@responses.activate
def test_cpopg_lote_com_processo_ausente() -> None:
    """CNJ que a busca não acha vira linha só com ``id_cnj``, sem motivo, e o lote segue."""
    _registrar("normal")
    responses.add(
        responses.GET,
        busca_url(API_URL_1G),
        json=_carregar("sem_resultado_busca.json"),
        match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": "0000000-00.2099.4.01.0000"})],
    )

    df = jus.scraper("trf1", sleep_time=0).cpopg([CNJ_SEM_RESULTADO, CNJ_NORMAL])

    assert list(df["id_cnj"]) == [CNJ_SEM_RESULTADO, CNJ_NORMAL]
    assert list(df["motivo_falha"]) == [None, None]
    assert pd.isna(df.iloc[0]["processo"])
    assert df.iloc[1]["processo"] == "1008828-35.2021.4.01.3502"
    assert len(df.iloc[1]["movimentacoes"]) == 106


@responses.activate
def test_cpopg_lote_sem_processo_lido_mantem_colunas_do_detalhe() -> None:
    """Sem nenhum CNJ lido, o DataFrame ainda traz as colunas do detalhe, vazias (#442)."""
    responses.add(responses.GET, busca_url(API_URL_1G), json=_carregar("sem_resultado_busca.json"))

    df = jus.scraper("trf1", sleep_time=0).cpopg(CNJ_SEM_RESULTADO)

    assert list(df.columns) == ["id_cnj", *COLUNAS_DETALHE, "motivo_falha"]
    assert df.iloc[0][list(COLUNAS_DETALHE)].isna().all()


@responses.activate
def test_cpopg_download_e_parse_igualam_o_cpopg() -> None:
    """O fluxo em duas etapas devolve os dicionários da API e o mesmo DataFrame, sem ``motivo_falha``."""
    _registrar("normal")
    scraper = jus.scraper("trf1", sleep_time=0)
    brutos = scraper.cpopg_download(CNJ_NORMAL)
    assert brutos[0] is not None
    assert set(brutos[0]) == {"busca", "dados", *RECURSOS_PAGINADOS}

    df = scraper.cpopg_parse(brutos, [CNJ_NORMAL])
    assert "motivo_falha" not in df.columns
    assert df.iloc[0]["processo"] == "1008828-35.2021.4.01.3502"

    pd.testing.assert_frame_equal(scraper.cpopg_parse(brutos=brutos, id_cnj_list=[CNJ_NORMAL]), df)


def test_cpopg_parse_recusa_entradas_do_portal_antigo_e_exige_brutos_e_cnjs() -> None:
    parse: Any = jus.scraper("trf1").cpopg_parse  # os usos removidos também não passam no mypy
    with pytest.raises(TypeError, match="não o HTML"):
        parse(brutos=["<html></html>"], id_cnj_list=[CNJ_NORMAL])
    with pytest.raises(TypeError, match="htmls"):
        parse(htmls=[None], id_cnj_list=[CNJ_NORMAL])
    with pytest.raises(TypeError, match="htmls"):
        parse([None], [CNJ_NORMAL], htmls=[None])
    with pytest.raises(TypeError, match="brutos"):
        parse(id_cnj_list=[CNJ_NORMAL])
    with pytest.raises(TypeError, match=r"^TRF1Scraper\.cpopg_parse exige id_cnj_list com a lista de brutos$"):
        parse([None])
    with pytest.raises(TypeError, match=r"^TRF1Scraper\.cposg_parse exige id_cnj_list com a lista de brutos$"):
        jus.scraper("trf1").cposg_parse([None])


def test_parse_diz_quais_tipos_recebeu_no_lugar_dos_envelopes() -> None:
    """A mensagem do bruto que não é dicionário lista os tipos recebidos e manda baixar de novo."""
    brutos: Any = ["<html></html>", b"<html></html>", None]
    with pytest.raises(TypeError) as erro:
        jus.scraper("trf1").cpopg_parse(brutos, [CNJ_NORMAL, CNJ_PAGINADO, CNJ_SEM_RESULTADO])
    assert str(erro.value) == (
        "TRF1: os brutos agora são os dicionários com os envelopes JSON da API que o *_download devolve, "
        "não o HTML do portal antigo (recebido: bytes, str). Baixe de novo com o *_download."
    )


def test_construtor_guarda_a_sigla_e_o_intervalo() -> None:
    """Sem argumentos, a sigla do tribunal e ``sleep_time`` 1.0; o ``sleep_time`` passado chega ao raspador."""
    padrao = jus.scraper("trf1")
    assert (padrao.tribunal_name, padrao.sleep_time) == ("TRF1", 1.0)
    ajustado = jus.scraper("trf1", sleep_time=0.5)
    assert (ajustado.tribunal_name, ajustado.sleep_time) == ("TRF1", 0.5)


@responses.activate
def test_cpopg_cnj_invalido_vira_entrada_invalida_sem_pedido() -> None:
    """O número que não é CNJ sai ``entrada_invalida``, sem ir à busca, e o lote segue."""
    _registrar("normal")
    with pytest.warns(UserWarning, match=r"^TRF1Scraper\.cpopg: 1 consulta.*processo 123: entrada_invalida"):
        df = jus.scraper("trf1", sleep_time=0).cpopg(["123", CNJ_NORMAL])

    assert df["id_cnj"].tolist() == ["123", CNJ_NORMAL]
    assert df["motivo_falha"].tolist() == ["entrada_invalida", None]
    assert df.iloc[1]["processo"] == "1008828-35.2021.4.01.3502"
    params = [params_enviados(chamada.request) for chamada in responses.calls]
    assert [p["numeroProcesso"] for p in params if "numeroProcesso" in p] == ["1008828-35.2021.4.01.3502"]


def test_recusa_limite_de_renovacoes_do_portal_antigo() -> None:
    with pytest.raises(TypeError, match="max_renovacoes_falhas_seguidas"):
        jus.scraper("trf1", max_renovacoes_falhas_seguidas=3)
    with pytest.raises(TypeError, match="positional argument"):
        jus.scraper("trf1", 0, None, 1.0, 3)


def test_cpopg_kwargs_desconhecidos_e_download_pecas_so_por_nome() -> None:
    """Kwarg desconhecido levanta ``TypeError``; ``download_pecas`` não é posicional."""
    scraper = jus.scraper("trf1")
    assert_unknown_kwarg_raises(scraper.cpopg, "filtro_inexistente", CNJ_NORMAL)
    cpopg: Any = scraper.cpopg  # a chamada posicional, recusada, não passa no mypy
    with pytest.raises(TypeError, match="positional argument"):
        cpopg(CNJ_NORMAL, True)  # noqa: FBT003 - o teste confere que o booleano posicional é recusado


def test_perfis_http_sem_retry_de_rede() -> None:
    """O TRF1 respondeu sem travar: timeout com teto e sem nova tentativa de rede (padrão do core)."""
    perfis = TRF1Scraper.perfis_http
    assert perfis["api"].timeout == (10.0, 60.0)
    assert perfis["api"].expect_json
    assert not perfis["api"].retry_on_timeout
    assert not perfis["documento"].retry_on_connection_error


@responses.activate
def test_cpopg_download_pecas_grava_pdf(tmp_path) -> None:
    """Com ``download_pecas=True``, cada documento vira ``<diretorio>/<cnj>/<id>.pdf``."""
    _registrar("paginado")
    pdf = load_sample_bytes("trf1", "cpopg_pecas/documento.pdf")
    ids = [d["id"] for d in _itens("paginado", "documentos")]
    for id_documento in ids:
        responses.add(
            responses.GET,
            documento_download_url(API_URL_1G, id_documento),
            body=pdf,
            content_type="application/pdf",
            match=[matchers.header_matcher({"Content-Type": "application/json", "Accept": "application/pdf"})],
        )

    df = jus.scraper("trf1", sleep_time=0).cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(tmp_path))

    esperados = [str(tmp_path / CNJ_PAGINADO / f"{i}.pdf") for i in ids]
    assert df.iloc[0]["pecas"] == esperados
    assert df.iloc[0]["pecas_falhas"] == []
    assert (tmp_path / CNJ_PAGINADO / f"{ids[0]}.pdf").read_bytes().startswith(b"%PDF")


@responses.activate
def test_cpopg_erro_ao_gravar_peca_encerra_o_lote(tmp_path, mocker) -> None:
    """Disco cheio na 2ª peça do 1º CNJ: ele sai com detalhe, a 1ª peça e o motivo.

    O erro de gravação encerra o lote (matriz de falhas de ``core/failures.py``):
    o 2º CNJ sai com o mesmo motivo, sem pedido. A gravação que falha no meio
    não deixa arquivo truncado nem apaga a cópia de uma coleta anterior.
    """
    _registrar("paginado")
    _registrar("normal")
    pdf = load_sample_bytes("trf1", "cpopg_pecas/documento.pdf")
    ids = [d["id"] for d in _itens("paginado", "documentos")]
    ids_normal = [d["id"] for d in _itens("normal", "documentos")]
    for id_documento in ids + ids_normal:
        responses.add(
            responses.GET, documento_download_url(API_URL_1G, id_documento), body=pdf, content_type="application/pdf"
        )
    anterior = tmp_path / CNJ_PAGINADO / f"{ids[1]}.pdf"
    anterior.parent.mkdir()
    anterior.write_bytes(b"coleta anterior")
    gravar = Path.write_bytes
    gravacoes = itertools.count(1)

    def disco_cheio_na_segunda(caminho: Path, conteudo: bytes) -> int:
        if next(gravacoes) == 2:
            gravar(caminho, conteudo[:10])  # o disco enche no meio da escrita
            raise OSError(errno.ENOSPC, "No space left on device")
        return gravar(caminho, conteudo)

    mocker.patch.object(Path, "write_bytes", autospec=True, side_effect=disco_cheio_na_segunda)

    with pytest.warns(UserWarning, match="erro_de_gravacao"):
        df = jus.scraper("trf1", sleep_time=0).cpopg(
            [CNJ_PAGINADO, CNJ_NORMAL], download_pecas=True, diretorio=str(tmp_path)
        )

    paginado, normal = df.iloc[0], df.iloc[1]
    assert paginado["processo"] == "1003063-27.2023.4.01.3304"
    assert paginado["motivo_falha"] == "erro_de_gravacao"
    assert paginado["pecas"] == [str(tmp_path / CNJ_PAGINADO / f"{ids[0]}.pdf")]
    assert paginado["pecas_falhas"] == [{"id": i, "motivo_falha": "erro_de_gravacao"} for i in ids[1:]]
    assert anterior.read_bytes() == b"coleta anterior"
    assert not list((tmp_path / CNJ_PAGINADO).glob("*.tmp"))
    _sem_pedido_pelo_erro_de_gravacao(normal)
    assert not any(i in url for i in ids[2:] for url in urls_enviadas())


@responses.activate
def test_cpopg_pasta_do_processo_que_nao_pode_ser_criada_encerra_o_lote(tmp_path) -> None:
    """Sem como criar ``<diretorio>/<cnj>``, as peças daquele processo param, e o lote para ali."""
    _registrar("paginado")
    _registrar("normal")
    pdf = load_sample_bytes("trf1", "cpopg_pecas/documento.pdf")
    ids = [d["id"] for d in _itens("paginado", "documentos")]
    ids_normal = [d["id"] for d in _itens("normal", "documentos")]
    for id_documento in ids + ids_normal:
        responses.add(
            responses.GET, documento_download_url(API_URL_1G, id_documento), body=pdf, content_type="application/pdf"
        )
    # Um arquivo com o nome da pasta do 1º processo: criar a pasta levanta ``FileExistsError``.
    (tmp_path / CNJ_PAGINADO).write_bytes(b"")

    with pytest.warns(UserWarning, match="erro_de_gravacao") as avisos:
        df = jus.scraper("trf1", sleep_time=0).cpopg(
            [CNJ_PAGINADO, CNJ_NORMAL], download_pecas=True, diretorio=str(tmp_path)
        )

    # As peças encerradas já estão no aviso do processo, não num segundo aviso de peças.
    assert not any("download(s) de peça" in str(aviso.message) for aviso in avisos)

    paginado, normal = df.iloc[0], df.iloc[1]
    assert paginado["processo"] == "1003063-27.2023.4.01.3304"
    assert paginado["motivo_falha"] == "erro_de_gravacao"
    assert paginado["pecas"] == []
    assert paginado["pecas_falhas"] == [{"id": i, "motivo_falha": "erro_de_gravacao"} for i in ids]
    _sem_pedido_pelo_erro_de_gravacao(normal)


def _sem_pedido_pelo_erro_de_gravacao(linha: pd.Series) -> None:
    """O processo depois do erro de gravação não é pedido: sai sem dados, com o motivo."""
    assert linha["processo"] is None
    assert linha["motivo_falha"] == "erro_de_gravacao"
    assert linha["pecas"] == []
    assert not any(linha["id_cnj"] in url.replace("-", "").replace(".", "") for url in urls_enviadas())


def test_data_distribuicao_lida_celula_a_celula():
    """``dataDistribuicao`` (ISO com hora, como em ``normal_dados.json``) sai em ``date`` em cada linha do lote.

    Com e sem fuso no mesmo lote, o ``pd.to_datetime`` levantaria e derrubaria o lote; depois de 2262, o do
    pandas 2 esvaziaria a data. O texto fora do ISO sai ``NaT``.
    """
    brutas = ["2021-12-22T10:25:23.531", "2021-12-22T23:10:17-03:00", "8201-01-01T00:00:00", None, "22/12/2021"]

    datas = tabela_de_processos([{"data_distribuicao": bruta} for bruta in brutas], [])["data_distribuicao"]

    assert datas.iloc[:3].tolist() == [date(2021, 12, 22), date(2021, 12, 22), date(8201, 1, 1)]
    assert datas.iloc[3:].isna().all()
