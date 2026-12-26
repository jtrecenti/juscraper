"""Retomada pelo método público: o laço comum de páginas no cjsg e o laço de itens nas consultas por processo.

Cada consulta por item entra como um ``LoteRetomavel`` do contrato do
tribunal, que guarda o wiring dele (o que é gravado, a chave do item, o que não
é pedido de novo).
"""
import contextlib

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.core.failures import notas_do_erro
from juscraper.utils.pagination.pasta import BANCO
from tests._helpers import LoteRetomavel
from tests.fixtures.capture.tjdft import PESQUISA_DUAS_PAGINAS
from tests.jusbr import _retomada_contract as jusbr
from tests.pdpj import _pdpj_retomada_contract as pdpj
from tests.stm._cjsg import add_page as pagina_stm
from tests.tjdft._cjsg_contract import TAMANHO_DOS_SAMPLES
from tests.tjdft._cjsg_contract import _add_page as pagina_tjdft
from tests.tjmg import _cposg_retomada_contract as tjmg_cposg
from tests.tjms import _acordao_retomada_contract as tjms
from tests.tjsp import _cpopg_retomada_contract as tjsp_cpopg
from tests.tjsp import _cposg_retomada_contract as tjsp_cposg
from tests.trf1 import _cpopg_retomada_contract as trf1
from tests.trf6 import _cpopg_retomada_contract as trf6

LOTES = {
    "tjsp_cpopg": tjsp_cpopg.lote_retomavel,
    "tjsp_cposg": tjsp_cposg.lote_retomavel,
    "tjmg_cposg": tjmg_cposg.lote_retomavel,
    "trf1_cpopg": trf1.lote_retomavel,
    "trf6_cpopg": trf6.lote_retomavel,
    "jusbr_cpopg": jusbr.lote_retomavel,
    "tjms_acordaos": tjms.lote_retomavel,
    "pdpj_documentos": pdpj.lote_retomavel,
}


def _stm(pesquisa, pagina, status):
    pagina_stm(pesquisa, pagina, f"results_normal_page_{pagina:02d}.html", status=status)


def _tjdft(pesquisa, pagina, status):
    pagina_tjdft(pesquisa, pagina, f"cjsg/todas_paginas_page_{pagina:02d}.json", status=status)


@pytest.mark.parametrize(
    ("sigla", "pesquisa", "registrar", "falha"),
    [("stm", '"corrupção ativa"', _stm, (3, 200)), ("tjdft", PESQUISA_DUAS_PAGINAS, _tjdft, (2, 10))],
)
@responses.activate
def test_cjsg_retoma_da_ultima_pagina_e_reabre_sem_rede(sigla, pesquisa, registrar, falha, tmp_path):
    ultima, parcial = falha
    filtros = {"tamanho_pagina": TAMANHO_DOS_SAMPLES} if sigla == "tjdft" else {}
    scraper = jus.scraper(sigla, sleep_time=0)
    for numero in range(1, ultima + 1):
        registrar(pesquisa, numero, 200)
    inteiro = scraper.cjsg(pesquisa, **filtros)
    responses.reset()

    for numero in range(1, ultima):
        registrar(pesquisa, numero, 200)
    registrar(pesquisa, ultima, 404)
    with pytest.raises(ColetaParcialError, match="mesma retomada=") as erro:
        scraper.cjsg(pesquisa, retomada=tmp_path, **filtros)
    assert len(erro.value.resultado) == parcial
    responses.reset()

    registrar(pesquisa, 1, 200)  # relê o total
    registrar(pesquisa, ultima, 200)
    novo = jus.scraper(sigla, sleep_time=0)
    pd.testing.assert_frame_equal(novo.cjsg(pesquisa, retomada=tmp_path, **filtros), inteiro)
    # Cada matcher identifica a página exata pelo corpo ou pela query.
    assert list(responses.calls) == [registro.calls[0] for registro in responses.registered()]
    responses.reset()

    pd.testing.assert_frame_equal(novo.cjsg(pesquisa, retomada=tmp_path, **filtros), inteiro)
    assert novo.cjsg_download(pesquisa, retomada=tmp_path, **filtros) == str(tmp_path)
    pd.testing.assert_frame_equal(novo.cjsg_parse(str(tmp_path)), inteiro)
    assert not responses.calls


@responses.activate
def test_tjdft_recusa_outro_tamanho_de_pagina(tmp_path):
    for numero in (1, 2):
        _tjdft(PESQUISA_DUAS_PAGINAS, numero, 200)
    jus.scraper("tjdft", sleep_time=0).cjsg(
        PESQUISA_DUAS_PAGINAS, tamanho_pagina=TAMANHO_DOS_SAMPLES, retomada=tmp_path
    )
    responses.reset()
    with pytest.raises(PastaRecusadaError, match="tamanho_pagina"):
        jus.scraper("tjdft").cjsg(PESQUISA_DUAS_PAGINAS, tamanho_pagina=20, retomada=tmp_path)
    assert not responses.calls


@pytest.mark.parametrize(
    ("sigla", "metodo", "argumentos"),
    [
        ("stm", "cjsg", ['"corrupção ativa"']),
        ("tjsp", "cpopg", [tjsp_cpopg.IDS]),
        ("falcao", "listar_decisoes", ["dano moral"]),
        ("stf", "listar_decisoes", []),
    ],
)
@pytest.mark.parametrize("arquivo", [BANCO, "user-file"])
@responses.activate
def test_recusa_pasta_sem_requisitar_nem_apagar(sigla, metodo, argumentos, arquivo, tmp_path):
    motivo = "corrompido" if arquivo == BANCO else "não é de uma retomada: tem user-file"
    (tmp_path / arquivo).write_bytes(b"corrompido")
    with pytest.raises(PastaRecusadaError, match=motivo):
        getattr(jus.scraper(sigla), metodo)(*argumentos, retomada=tmp_path)
    assert not responses.calls
    if arquivo != BANCO:
        assert list(tmp_path.iterdir()) == [tmp_path / arquivo]
    assert (tmp_path / arquivo).read_bytes() == b"corrompido"


def _avisos(lote: LoteRetomavel):
    """O aviso de toda chamada do lote (a falha definitiva entre os itens), ou nenhum."""
    return pytest.warns(UserWarning, match=lote.aviso) if lote.aviso else contextlib.nullcontext()


def _iguais(obtido, esperado, **opcoes) -> None:
    """Compara a saída do lote: um ``DataFrame`` ou, no ``cpopg`` do TJSP, as tabelas por nome."""
    if isinstance(esperado, dict):
        assert list(obtido) == list(esperado)
        for nome, tabela in esperado.items():
            pd.testing.assert_frame_equal(obtido[nome], tabela, obj=nome, **opcoes)
    else:
        pd.testing.assert_frame_equal(obtido, esperado, **opcoes)


def _motivos(lote: LoteRetomavel, saida, item) -> set:
    """Os ``motivo_falha`` das linhas do ``item`` na saída."""
    tabela = lote.tabela(saida)
    linhas = tabela[tabela[lote.chave] == item]
    assert len(linhas) > 0
    return {None if pd.isna(motivo) else motivo for motivo in linhas["motivo_falha"]}


@pytest.mark.parametrize("fabrica", LOTES.values(), ids=LOTES.keys())
@responses.activate
def test_lote_interrompido_retoma_so_o_que_falta_e_da_o_mesmo_resultado(fabrica, tmp_path, mocker):
    """A interrupção no último item derruba o lote; o download retoma pedindo só ele.

    A pasta completa serve ao método composto sem pedir nada, recusa os itens
    em outra ordem e dá a mesma saída da coleta sem pasta.
    """
    mocker.patch("time.sleep")
    lote = fabrica(tmp_path, mocker)
    *antes, ultimo = lote.itens
    pasta = tmp_path / "retomada"
    for item in antes:
        lote.registrar(item)
    interrupcao = lote.interrupcao or KeyboardInterrupt()
    lote.registrar(ultimo, interrupcao)
    with pytest.raises(type(interrupcao)) as erro:
        lote.consultar(lote.itens, pasta)
    # Só o Ctrl-C leva a pasta numa nota: repetir a chamada não resolve a instalação quebrada.
    anotada = any(str(pasta) in nota for nota in notas_do_erro(erro.value))
    assert anotada is isinstance(interrupcao, KeyboardInterrupt)
    responses.reset()

    lote.registrar(ultimo)
    with _avisos(lote):
        lida = lote.ler((lote.baixar or lote.consultar)(lote.itens, pasta))
    assert lote.pedidos() == [ultimo]
    lote.conferir(lida)
    responses.reset()

    with _avisos(lote):
        _iguais(lote.consultar(lote.itens, pasta), lida)
    with pytest.raises(PastaRecusadaError, match=lote.recusa):
        lote.consultar(lote.itens[::-1], pasta)
    assert not responses.calls

    for item in lote.itens:
        lote.registrar(item)
    with _avisos(lote):
        sem_pasta = lote.consultar(lote.itens, None)
    _iguais(lote.normalizar(lida), lote.normalizar(sem_pasta), check_dtype=False)


@pytest.mark.parametrize(
    ("erro", "motivo"),
    [(requests.ConnectionError("caiu"), "conexao"), (AttributeError("quebrou"), "resposta_inesperada")],
    ids=["conexao", "erro_do_raspador"],
)
@pytest.mark.parametrize("fabrica", LOTES.values(), ids=LOTES.keys())
@responses.activate
def test_lote_pede_de_novo_so_a_falha_passageira(fabrica, erro, motivo, tmp_path, mocker):
    """A queda da conexão ou o erro do raspador no último item vira linha com o motivo, e o lote segue.

    O motivo não é definitivo: a chamada seguinte pede só esse item, e ele sai do aviso.
    """
    mocker.patch("time.sleep")
    lote = fabrica(tmp_path, mocker)
    *antes, ultimo = lote.itens
    pasta = tmp_path / "retomada"
    for item in antes:
        lote.registrar(item)
    lote.registrar(ultimo, erro)
    with pytest.warns(UserWarning, match=motivo):
        primeira = lote.consultar(lote.itens, pasta)
    assert _motivos(lote, primeira, ultimo) == {motivo}
    responses.reset()

    lote.registrar(ultimo)
    with _avisos(lote) as avisos:  # sem aviso esperado, qualquer um levanta (``filterwarnings = error``)
        segunda = lote.consultar(lote.itens, pasta)

    assert lote.pedidos() == [ultimo]
    assert _motivos(lote, segunda, ultimo) == {None}
    assert not any(motivo in str(aviso.message) for aviso in avisos or [])
