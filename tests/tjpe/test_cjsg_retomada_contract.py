"""Contrato da ``retomada=`` no cjsg do TJPE: a busca dos dois meios e a dividida por data, interrompidas e retomadas.

Os portais de mentira são os de ``test_cjsg_meios_contract.py`` (a busca dos
físicos e depois a dos eletrônicos, duas páginas cada) e de
``test_cjsg_teto_contract.py`` (a escolha no teto de 12 a 13/01/2010, partida
em dois dias: o 13 com 4 acórdãos numa página, o 12 sem documento). Cada
sessão registra os pedidos que espera, na ordem (``OrderedRegistry``, que
consome cada um ao responder): o pedido a mais, ou o que sobrar, reprova o teste.
"""
from __future__ import annotations

import json
import warnings
from collections.abc import Iterator
from contextlib import contextmanager

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.pagination import chaves as chaves_mod
from juscraper.utils.pagination.retomada import INDICE
from tests._helpers import load_sample
from tests.tjpe.test_cjsg_contract import (
    BOTAO_ACORDAOS,
    BOTAO_MONOCRATICAS,
    CONSULTA_URL,
    RESULTADO_URL,
    _add_get_consulta,
    _add_post_consulta,
)
from tests.tjpe.test_cjsg_meios_contract import _add_busca
from tests.tjpe.test_cjsg_teto_contract import _add_busca_com_datas, _add_lista, _cjsg

pytestmark = [
    pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning", "ignore:.*somaram:UserWarning"),
]


@pytest.fixture(autouse=True)
def _portal(mocker):
    mocker.patch("time.sleep")
    with responses.mock:
        yield


@contextmanager
def _sessao() -> Iterator[responses.RequestsMock]:
    """Os pedidos de uma sessão, registrados no bloco na ordem esperada; ao sair, todos têm de ter sido feitos."""
    responses.mock.reset()
    responses.mock._set_registry(OrderedRegistry)  # noqa: SLF001 - o registro ordenado entre sessões, como em activate
    yield responses.mock
    assert responses.mock.registered() == []


def _meios(tmp_path=None, **kwargs) -> pd.DataFrame:
    return jus.scraper("tjpe").cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path, **kwargs)


def test_meios_interrompidos_no_segundo_retomam_sem_pedir_as_paginas_do_primeiro(tmp_path):
    with _sessao():
        _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
        _add_busca("ELETRONICO", "eletronico_resultado.html", "eletronico_pagina_02.xml")
        sem_retomada = _meios()

    with _sessao() as rsps:
        _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
        _add_busca("ELETRONICO", "eletronico_resultado.html")
        rsps.add(responses.POST, RESULTADO_URL, status=404)
        with pytest.raises(ColetaParcialError, match="mesma retomada=") as erro:
            _meios(tmp_path)
    assert list(erro.value.resultado["meio_tramitacao"]) == ["FISICO"] * 10 + ["ELETRONICO"] * 5

    # Os físicos, completos, só abrem a busca (o total de agora), sem escolher a lista; dos eletrônicos, só falta
    # a página 2.
    with _sessao() as rsps:
        _add_get_consulta()
        _add_post_consulta("cjsg/escolha_janela.html")
        _add_busca("ELETRONICO", "eletronico_resultado.html", "eletronico_pagina_02.xml")
        df = _meios(tmp_path)
        assert len(rsps.calls) == 6

    pd.testing.assert_frame_equal(df, sem_retomada)


def test_falha_ao_abrir_o_segundo_meio_levanta_com_a_pasta(tmp_path):
    with _sessao() as rsps:
        _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
        rsps.add(responses.GET, CONSULTA_URL, status=404)
        with pytest.raises(ColetaParcialError, match="Parou na busca com meio_tramitacao='ELETRONICO'") as erro:
            _meios(tmp_path)

    assert list(erro.value.resultado["meio_tramitacao"]) == ["FISICO"] * 10


def _teto(sessao_da_janela_12) -> None:
    """A busca no teto e a janela do dia 13, com a lista; ``sessao_da_janela_12`` registra a do dia 12."""
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    _add_busca_com_datas("13/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
    _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")
    sessao_da_janela_12()


def _janela_12() -> None:
    _add_busca_com_datas("12/01/2010", "12/01/2010", "cjsg/no_results_todos.html")


def test_divisao_interrompida_retoma_sem_abrir_a_janela_completa(tmp_path):
    with _sessao():
        _teto(_janela_12)
        sem_retomada = _cjsg()

    # O dia 13 vai para a pasta; a busca do dia 12 cai ao abrir.
    with _sessao() as rsps:
        _teto(lambda: rsps.add(responses.GET, CONSULTA_URL, status=404))
        parou = r"mesma retomada=.*Parou na janela de data_julgamento de 2010-01-12"
        with pytest.raises(ColetaParcialError, match=parou):
            _cjsg(retomada=tmp_path)

    # A retomada abre a busca original (o total de agora) e a janela do dia 12; a do 13 não é aberta de novo.
    with _sessao() as rsps:
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
        _janela_12()
        df = _cjsg(retomada=tmp_path)
        assert len(rsps.calls) == 4

    pd.testing.assert_frame_equal(df, sem_retomada)

    # Completa, só a busca original.
    with _sessao() as rsps:
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
        pd.testing.assert_frame_equal(_cjsg(retomada=tmp_path), sem_retomada)
        assert len(rsps.calls) == 2


def _chaves_da_pasta(pasta) -> list:
    """As chaves de documento gravadas no ``indice.jsonl`` da pasta, de todas as partes."""
    linhas = (pasta / INDICE).read_text(encoding="utf-8").splitlines()
    return [chave for linha in linhas for chave in json.loads(linha).get("chaves", [])]


def test_pasta_guarda_o_resumo_do_documento_e_nao_o_texto(tmp_path):
    """A chave do documento é ele inteiro, com a ementa; o índice da pasta guarda só o resumo (71 caracteres).

    Medido nos samples em 09/12/2026: o documento inteiro como texto JSON tinha 9,3 mil caracteres por
    documento, em média (até 35 mil), a cada página gravada, nos dois caminhos (meios e divisão).
    """
    with _sessao():
        _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
        _add_busca("ELETRONICO", "eletronico_resultado.html", "eletronico_pagina_02.xml")
        _meios(tmp_path / "meios")
    with _sessao():
        _teto(_janela_12)
        _cjsg(retomada=tmp_path / "divisao")

    for pasta, n_documentos in (("meios", 20), ("divisao", 4)):
        chaves = _chaves_da_pasta(tmp_path / pasta)
        assert len(chaves) == n_documentos
        assert all(chave.startswith("sha256:") and len(chave) == 71 for chave in chaves), pasta


def test_pasta_com_o_documento_inteiro_na_chave_segue_retomavel(tmp_path, monkeypatch):
    """A pasta gravada antes do resumo, com o texto do documento na chave, retoma e tira os repetidos dela.

    A janela do dia 13 vai para a pasta como antes (sem limite de tamanho na chave); na retomada, a janela
    do dia 12 traz a mesma monocrática (sem data, que o portal não publica), que sai como repetida: a
    chave longa lida do índice dá o mesmo resumo que a do documento novo.
    """

    def janela(dia: str) -> None:
        _add_busca_com_datas(dia, dia, "cjsg/escolha_janela.html")
        _add_lista(BOTAO_MONOCRATICAS, "cjsg/janela_monocraticas.html")

    with _sessao() as rsps, monkeypatch.context() as antes:
        antes.setattr(chaves_mod, "LIMITE_DA_CHAVE", 10**9)
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
        janela("13/01/2010")
        rsps.add(responses.GET, CONSULTA_URL, status=404)
        with pytest.raises(ColetaParcialError):
            _cjsg("monocraticas", retomada=tmp_path)
    (chave,) = _chaves_da_pasta(tmp_path)
    assert len(chave) > 200
    gravado = (tmp_path / INDICE).read_text(encoding="utf-8")

    with _sessao():
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
        janela("12/01/2010")
        df = _cjsg("monocraticas", retomada=tmp_path)

    assert len(df) == 1
    assert (tmp_path / INDICE).read_text(encoding="utf-8").startswith(gravado)


def _inventario(retomada=None) -> pd.DataFrame:
    return jus.scraper("tjpe").cjsg(
        "inventário",
        data_julgamento_inicio="14/01/2025",
        data_julgamento_fim="15/01/2025",
        meio_tramitacao="ELETRONICO",
        tipo_decisao="todos",
        retomada=retomada,
    )


def _divisao_de_inventario(janela_14=None) -> None:
    """A busca "todos" no teto de 14 a 15/01/2025: o dia 15 só com uma monocrática, o 14 sem documento."""
    _add_busca_com_datas("14/01/2025", "15/01/2025", "cjsg/escolha_teto.html", meio="ELETRONICO")
    _add_busca_com_datas("15/01/2025", "15/01/2025", "cjsg/um_documento_escolha.html", meio="ELETRONICO")
    _add_lista(BOTAO_MONOCRATICAS, "cjsg/um_documento_resultado.html")
    if janela_14 is None:
        _add_busca_com_datas("14/01/2025", "14/01/2025", "cjsg/no_results_todos.html", meio="ELETRONICO")
    else:
        janela_14()


def test_todos_dividido_retoma_sem_abrir_a_janela_completa(tmp_path):
    """Em ``"todos"``, cada janela baixa as listas dos dois tipos, cada uma na sua parte da pasta.

    O dia 15 não tem acórdão: só a lista das monocráticas é pedida. A
    retomada não abre de novo a janela do dia 15, completa, e continua na
    janela que faltou.
    """
    with _sessao():
        _divisao_de_inventario()
        sem_retomada = _inventario()
    assert len(sem_retomada) == 1

    with _sessao() as rsps:
        _divisao_de_inventario(lambda: rsps.add(responses.GET, CONSULTA_URL, status=404))
        with pytest.raises(ColetaParcialError, match="Parou na janela de data_julgamento de 2025-01-14"):
            _inventario(tmp_path)

    # A busca original, para ler o total de agora, e a janela do dia 14; mais nada.
    with _sessao() as rsps:
        _add_busca_com_datas("14/01/2025", "15/01/2025", "cjsg/escolha_teto.html", meio="ELETRONICO")
        _add_busca_com_datas("14/01/2025", "14/01/2025", "cjsg/no_results_todos.html", meio="ELETRONICO")
        df = _inventario(tmp_path)
        assert len(rsps.calls) == 4

    pd.testing.assert_frame_equal(df, sem_retomada)


def test_parametro_diferente_na_mesma_pasta_levanta_antes_da_busca(tmp_path):
    with _sessao():
        _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
        _meios(tmp_path, meio_tramitacao="FISICO")

    with _sessao(), pytest.raises(ValueError, match="tipo_decisao"):
        _meios(tmp_path, meio_tramitacao="FISICO", tipo_decisao="todos")


def test_busca_que_passa_do_teto_na_retomada_recomeca_dividida(tmp_path):
    """A busca baixada sem divisão que agora chega ao teto mudou de total: recomeça dividida, com aviso.

    As páginas do laço comum saem do resultado (os arquivos ficam); sem isso, a divisão baixaria de novo,
    à parte, o que a pasta tem, e a pasta juntaria as duas.
    """
    with _sessao():
        _teto(_janela_12)
        dividida = _cjsg()

    with _sessao():
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
        _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")
        assert len(_cjsg(retomada=tmp_path)) == 4
    arquivos = sorted(tmp_path.rglob("*.parquet"))

    with _sessao():
        _teto(_janela_12)
        with warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter("always")
            df = _cjsg(retomada=tmp_path)

    pd.testing.assert_frame_equal(df, dividida)
    textos = [str(aviso.message) for aviso in avisos]
    assert any("passou do teto" in texto and "dividida por data" in texto for texto in textos)
    assert arquivos
    assert all(arquivo.exists() for arquivo in arquivos)


def test_retomada_da_divisao_com_a_escolha_vazia_nao_avisa_de_busca_vazia(tmp_path):
    """A busca dividida segue dividida na retomada, e o que está na pasta não é "Nenhum documento encontrado".

    Na retomada, a escolha da busca original volta sem documento (a pesquisa
    fora do ar); o caminho é o da primeira sessão, e os avisos o seguem.
    """
    with _sessao():
        _teto(_janela_12)
        sem_retomada = _cjsg(retomada=tmp_path)

    with _sessao() as rsps:
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/no_results_todos.html")
        with warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter("always")
            df = _cjsg(retomada=tmp_path)
        assert len(rsps.calls) == 2

    pd.testing.assert_frame_equal(df, sem_retomada)
    assert not any("Nenhum documento encontrado" in str(aviso.message) for aviso in avisos)


def test_todos_no_teto_sem_divisao_com_retomada_avisa_do_teto_uma_vez(tmp_path):
    """Com ``retomada``, cada lista grava na sua parte da pasta, e o aviso do teto continua saindo uma vez."""
    escolha = load_sample("tjpe", "cjsg/escolha_janela.html").replace(
        "4 documentos encontrados", "999 documentos encontrados"
    )
    with _sessao():
        _add_get_consulta()
        responses.add(responses.POST, CONSULTA_URL, body=escolha)
        _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")
        _add_lista(BOTAO_MONOCRATICAS, "cjsg/janela_monocraticas.html")
        with warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter("always")
            df = _cjsg("todos", auto_chunk=False, retomada=tmp_path)

    assert len(df) == 5
    assert sum("parou no teto" in str(aviso.message) for aviso in avisos) == 1
