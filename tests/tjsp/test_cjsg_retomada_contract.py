"""Contrato da ``retomada=`` no cjsg e no cjpg da família eSAJ (pelo TJSP).

Com ``retomada``, o laço próprio do eSAJ dá lugar ao laço comum, com a
página 1 lida na abertura da busca (``pagina_1``); a busca dividida em
janelas (``auto_chunk``) grava cada janela na sua parte da pasta, e a busca
só com início guarda o fim da primeira sessão.
"""
import contextlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from tests._helpers import corpo_enviado, load_sample_bytes, url_enviada

CJSG = "https://esaj.tjsp.jus.br/cjsg"
CJPG = "https://esaj.tjsp.jus.br/cjpg"
PESQUISA = "dano moral"
UMA_PAGINA = "cjsg/numero_recurso.html"  # 1 acórdão: a busca inteira cabe numa página


def _add_post() -> None:
    responses.add(
        responses.POST,
        f"{CJSG}/resultadoCompleta.do",
        body=load_sample_bytes("tjsp", "cjsg/post_initial.html"),
        content_type="text/html; charset=latin-1",
    )


def _add_get(pagina: int, sample: str | None = None, *, status: int = 200) -> None:
    responses.add(
        responses.GET,
        f"{CJSG}/trocaDePagina.do",
        body=b"" if sample is None else load_sample_bytes("tjsp", sample),
        status=status,
        content_type="text/html; charset=latin-1",
        match=[query_param_matcher({"tipoDeDecisao": "A", "pagina": str(pagina)})],
    )


def _gets_pedidos() -> list[int]:
    return [
        int(parse_qs(url_enviada(call.request).split("?", 1)[1])["pagina"][0])
        for call in responses.calls
        if call.request.method == "GET"
    ]


def _paginas_gravadas(pasta) -> list[tuple[str, int]]:
    with contextlib.closing(sqlite3.connect(pasta / "retomada.sqlite")) as con:
        linhas = con.execute(
            "SELECT u.parte, u.numero FROM unidades u JOIN partes p ON u.parte = p.chave "
            "WHERE u.ordem_tabela = 0 ORDER BY p.ordem_aparicao, u.numero"
        ).fetchall()
    return [(str(parte), int(numero)) for parte, numero in linhas]


def _ordenada(tabela: pd.DataFrame) -> pd.DataFrame:
    """A leitura da pasta de HTML segue a ordem do disco; a da retomada, a da coleta."""
    return tabela.sort_values("cd_acordao").reset_index(drop=True)


@responses.activate
def test_cjsg_interrompido_retoma_sem_repetir(tmp_path, mocker):
    mocker.patch("time.sleep")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "html"))
    _add_post()
    _add_get(1, "cjsg/results_normal_page_01.html")
    _add_get(2, "cjsg/results_normal_page_02.html")
    sem_retomada = tjsp.cjsg(PESQUISA, paginas=range(1, 3))
    responses.reset()

    pasta = tmp_path / "coleta"
    _add_post()
    _add_get(1, "cjsg/results_normal_page_01.html")
    _add_get(2, status=404)
    with pytest.raises(ColetaParcialError) as erro:
        tjsp.cjsg(PESQUISA, paginas=range(1, 3), retomada=pasta)
    assert len(erro.value.resultado) > 0
    responses.reset()

    _add_post()
    _add_get(1, "cjsg/results_normal_page_01.html")
    _add_get(2, "cjsg/results_normal_page_02.html")
    df = tjsp.cjsg(PESQUISA, paginas=range(1, 3), retomada=pasta)

    # A página 1 abre a busca (é dela o total), mas não é gravada de novo.
    assert _gets_pedidos() == [1, 2]
    assert _paginas_gravadas(pasta) == [("", 1), ("", 2)]
    pd.testing.assert_frame_equal(_ordenada(df), _ordenada(sem_retomada))
    assert pasta.is_dir()  # a pasta da retomada fica; a das páginas HTML sai depois da leitura
    pasta_devolvida = tjsp.cjsg_download(PESQUISA, paginas=range(1, 3), retomada=pasta)
    pd.testing.assert_frame_equal(tjsp.cjsg_parse(pasta_devolvida), df)


@responses.activate
def test_cjsg_com_outra_busca_recusa_a_pasta_antes_de_requisitar(tmp_path, mocker):
    mocker.patch("time.sleep")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "html"))
    _add_post()
    _add_get(1, "cjsg/results_normal_page_01.html")
    tjsp.cjsg(PESQUISA, paginas=1, retomada=tmp_path / "coleta")
    n_chamadas = len(responses.calls)

    with pytest.raises(PastaRecusadaError, match="pesquisa"):
        tjsp.cjsg("outra busca", paginas=1, retomada=tmp_path / "coleta")
    assert len(responses.calls) == n_chamadas


@responses.activate(registry=OrderedRegistry)
@pytest.mark.filterwarnings("ignore:TJSP.*fora do intervalo pedido:UserWarning")  # a amostra é de 01/10/2026
def test_cjsg_dividido_em_janelas_grava_cada_uma_e_nao_pede_a_completa(tmp_path, mocker):
    """Dois anos dão duas janelas; a que falha para a coleta, e a retomada pede só a que falta."""
    mocker.patch("time.sleep")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "html"))
    datas: dict[str, Any] = {"data_julgamento_inicio": "01/01/2024", "data_julgamento_fim": "31/12/2025"}
    for _ in range(2):
        _add_post()
        _add_get(1, UMA_PAGINA)
    sem_retomada = tjsp.cjsg(PESQUISA, **datas)
    responses.reset()

    pasta = tmp_path / "coleta"
    _add_post()
    _add_get(1, UMA_PAGINA)
    _add_post()
    _add_get(1, status=404)
    with pytest.raises(ColetaParcialError) as erro:
        tjsp.cjsg(PESQUISA, retomada=pasta, **datas)
    assert len(erro.value.resultado) == len(sem_retomada)
    responses.reset()

    _add_post()
    _add_get(1, UMA_PAGINA)
    df = tjsp.cjsg(PESQUISA, retomada=pasta, **datas)

    assert [call.request.method for call in responses.calls] == ["POST", "GET"]
    assert [janela for janela, _ in _paginas_gravadas(pasta)] == ["01_01_2024_31_12_2024", "01_01_2025_31_12_2025"]
    # As duas janelas trazem os mesmos acórdãos: a leitura da pasta tira os repetidos, como a divisão sem retomada.
    pd.testing.assert_frame_equal(_ordenada(df), _ordenada(sem_retomada))


@responses.activate(registry=OrderedRegistry)
@pytest.mark.filterwarnings("ignore:TJSP.*fora do intervalo pedido:UserWarning")  # a amostra é de 01/10/2026
def test_cjsg_dividido_tira_os_repetidos_tambem_do_parcial(tmp_path, mocker):
    """As duas primeiras janelas gravam o mesmo acórdão; a terceira falha, e o parcial o traz uma vez."""
    mocker.patch("time.sleep")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "html"))
    for _ in range(2):
        _add_post()
        _add_get(1, UMA_PAGINA)
    _add_post()
    _add_get(1, status=404)
    with pytest.raises(ColetaParcialError) as erro:
        tjsp.cjsg(
            PESQUISA, data_julgamento_inicio="01/01/2023", data_julgamento_fim="31/12/2025",
            retomada=tmp_path / "coleta",
        )
    assert len(_paginas_gravadas(tmp_path / "coleta")) == 2
    assert len(erro.value.resultado) == 1


@responses.activate
def test_cjsg_completo_nao_abre_a_busca_de_novo(tmp_path, mocker):
    mocker.patch("time.sleep")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "html"))
    _add_post()
    _add_get(1, "cjsg/results_normal_page_01.html")
    _add_get(2, "cjsg/results_normal_page_02.html")
    df = tjsp.cjsg(PESQUISA, paginas=range(1, 3), retomada=tmp_path / "coleta")
    responses.reset()

    pd.testing.assert_frame_equal(tjsp.cjsg(PESQUISA, paginas=range(1, 3), retomada=tmp_path / "coleta"), df)
    assert len(responses.calls) == 0


def test_cjsg_dividido_recusa_paginas(tmp_path):
    with pytest.raises(ValueError, match="paginas"):
        jus.scraper("tjsp").cjsg(
            PESQUISA, paginas=1, data_julgamento_inicio="01/01/2024", data_julgamento_fim="31/12/2025",
            retomada=tmp_path,
        )


def _no_dia(mocker, dia: datetime) -> None:
    class _Relogio(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ARG003 - assinatura de datetime.now
            return dia

    mocker.patch("juscraper.utils.params.datetime", _Relogio)


@responses.activate
@pytest.mark.parametrize("inicio", ["01/06/2026", "01/06/2025"], ids=["uma-janela", "duas-janelas"])
def test_cjsg_so_com_inicio_retoma_em_outro_dia_com_o_fim_da_primeira_sessao(tmp_path, mocker, inicio):
    mocker.patch("time.sleep")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "html"))
    pasta = tmp_path / "coleta"
    _no_dia(mocker, datetime(2026, 12, 1, 12, tzinfo=UTC))
    _add_post()
    _add_get(1, status=404)
    with pytest.warns(UserWarning, match="01/12/2026"), pytest.raises(Exception):  # noqa: B017, PT011 - a falha antes de gravar sobe como veio
        tjsp.cjsg(PESQUISA, data_julgamento_inicio=inicio, retomada=pasta)
    with contextlib.closing(sqlite3.connect(pasta / "retomada.sqlite")) as con:
        fins = json.loads(con.execute("SELECT valor FROM meta WHERE chave = 'fins_abertos'").fetchone()[0])
    assert fins == {"data_julgamento_fim": "01/12/2026"}
    responses.reset()

    _no_dia(mocker, datetime(2026, 12, 2, 12, tzinfo=UTC))
    _add_post()
    _add_get(1, UMA_PAGINA)
    _add_post()
    _add_get(1, UMA_PAGINA)
    with pytest.warns(UserWarning, match="primeira sessão desta retomada"):
        tjsp.cjsg(PESQUISA, data_julgamento_inicio=inicio, retomada=pasta)

    corpos = [corpo_enviado(call.request) for call in responses.calls if call.request.method == "POST"]
    assert "01%2F12%2F2026" in corpos[-1]  # o fim fica na última janela
    assert not any("02%2F12%2F2026" in corpo for corpo in corpos)


def _add_pesquisar(sample: str) -> None:
    responses.add(
        responses.GET, f"{CJPG}/pesquisar.do", body=load_sample_bytes("tjsp", sample),
        content_type="text/html; charset=utf-8",
    )


def _add_trocar(pagina: int, sample: str | None = None, *, status: int = 200) -> None:
    responses.add(
        responses.GET,
        f"{CJPG}/trocarDePagina.do",
        body=b"" if sample is None else load_sample_bytes("tjsp", sample),
        status=status,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher({"pagina": str(pagina), "conversationId": ""})],
    )


@responses.activate
def test_cjpg_interrompido_retoma_sem_repetir(tmp_path, mocker):
    mocker.patch("time.sleep")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "html"))
    _add_pesquisar("cjpg/results_normal_page_01.html")
    _add_trocar(2, "cjpg/results_normal_page_02.html")
    sem_retomada = tjsp.cjpg(PESQUISA, paginas=range(1, 3))
    responses.reset()

    pasta = tmp_path / "coleta"
    _add_pesquisar("cjpg/results_normal_page_01.html")
    _add_trocar(2, status=404)
    with pytest.raises(ColetaParcialError) as erro:
        tjsp.cjpg(PESQUISA, paginas=range(1, 3), retomada=pasta)
    assert "página 2 não baixada" in str(erro.value)
    responses.reset()

    _add_pesquisar("cjpg/results_normal_page_01.html")
    _add_trocar(2, "cjpg/results_normal_page_02.html")
    df = tjsp.cjpg(PESQUISA, paginas=range(1, 3), retomada=pasta)

    assert [url_enviada(call.request).split("?")[0].rsplit("/", 1)[1] for call in responses.calls] == [
        "pesquisar.do", "trocarDePagina.do",
    ]
    assert _paginas_gravadas(pasta) == [("", 1), ("", 2)]
    pd.testing.assert_frame_equal(
        df.sort_values("cd_processo").reset_index(drop=True),
        sem_retomada.sort_values("cd_processo").reset_index(drop=True),
    )
