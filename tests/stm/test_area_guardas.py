"""Guardas da área STM: as regras que valem para todos os métodos.

Cada teste cobre uma regra inteira, e não um método: o id inválido como linha
``entrada_invalida``, a pasta de ``retomada`` sem a lista de ids e o texto sem
os controles C1 do windows-1252, a resposta vazia pedida de novo numa
segunda rodada. O caminho único dos pedidos e o motivo comum da resposta vazia, que leem o fonte, ficam em
``tests/stm/test_area_guardas_gates.py``.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from typing import Any

import numpy as np
import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.common.texto import traduzir_c1_cp1252
from juscraper.courts.stm.listar_sessoes_parse import EPROC_URL
from juscraper.courts.stm.lote import PAUSA_ANTES_DA_SEGUNDA_RODADA
from juscraper.courts.stm.modais import MODAL_URL as MODAL_DO_ACORDAO_URL
from juscraper.courts.stm.movimentacoes_download import MODAL_URL as MODAL_DAS_MOVIMENTACOES_URL
from tests._helpers import avisos_de_falha, meta_da_retomada, queda_do_keep_alive
from tests.schemas._output_columns import LEITURAS, resultados_lidos

_IDS_INVALIDOS = [None, float("nan"), "", "nao-e-id"]
_LOTES: dict[str, Callable[..., pd.DataFrame]] = {
    "movimentacoes": lambda stm, ids, **kw: stm.movimentacoes(ids, **kw),
    "pautas": lambda stm, ids, **kw: stm.pautas(ids, **kw),
    "baixar_modais": lambda stm, ids, **kw: stm.baixar_modais(ids, **kw),
}


@pytest.mark.parametrize("metodo", list(_LOTES))
def test_id_invalido_vira_linha_entrada_invalida_sem_pedido(metodo):
    """Nos três lotes por id, o id fora da forma (e a célula vazia) sai ``entrada_invalida``, sem pedido."""
    with responses.RequestsMock() as rsps, pytest.warns(UserWarning, match="entrada_invalida"):
        df = _LOTES[metodo](jus.scraper("stm", sleep_time=0), _IDS_INVALIDOS)

    assert not rsps.calls
    assert set(df["motivo_falha"]) == {"entrada_invalida"}


@pytest.mark.parametrize("metodo", list(_LOTES))
@pytest.mark.parametrize("com_pasta", [False, True], ids=["sem-retomada", "com-retomada"])
def test_id_que_nao_e_texto_vira_linha_entrada_invalida(metodo, com_pasta, tmp_path):
    """O número do numpy e a data também são ids fora da forma: viram linha, sem pedido, com ou sem a pasta."""
    ids = [np.int64(3), pd.Timestamp("2024-01-01")]
    kwargs = {"retomada": tmp_path} if com_pasta else {}
    with responses.RequestsMock() as rsps, pytest.warns(UserWarning, match="entrada_invalida"):
        df = _LOTES[metodo](jus.scraper("stm", sleep_time=0), ids, **kwargs)

    assert not rsps.calls
    assert set(df["motivo_falha"]) == {"entrada_invalida"}


@pytest.mark.parametrize("metodo", list(_LOTES))
def test_retomada_guarda_a_impressao_dos_ids_e_nao_a_lista(metodo, tmp_path):
    """O manifesto da pasta guarda o sha256 da lista de ids, e não a lista, que vai a dezenas de milhares.

    A coluna ``string`` do pandas, com ``<NA>``, também vale: a célula vazia vira ``None`` antes do manifesto.
    """
    ids = pd.Series(["nao-e-id-de-teste", None], dtype="string")
    with responses.RequestsMock() as rsps, pytest.warns(UserWarning, match="entrada_invalida"):
        _LOTES[metodo](jus.scraper("stm", sleep_time=0), ids, retomada=tmp_path)

    assert not rsps.calls
    identidade = json.dumps(meta_da_retomada(tmp_path, "identidade"))
    assert "nao-e-id-de-teste" not in identidade
    assert re.search(r'"[0-9a-f]{64}"', identidade)


_ID_DO_PORTAL = "00a29c68e4e2bb49470a658c15b12c02"
_ID_SESSAO = "9" * 30
# A resposta vazia de cada lote: o modal só com tabulações, o modal de movimentações sem corpo e a pauta sem processo.
_VAZIO = {
    "baixar_modais": (responses.GET, MODAL_DO_ACORDAO_URL, "\t\t", _ID_DO_PORTAL),
    "movimentacoes": (responses.GET, MODAL_DAS_MOVIMENTACOES_URL, "", _ID_DO_PORTAL),
    "pautas": (responses.POST, EPROC_URL, '{"draw": 1, "recordsTotal": 0, "data": []}', _ID_SESSAO),
}
_VAZIO_NA_TABELA = {
    "baixar_modais": lambda df: df["vazio"].tolist() == [True],
    "movimentacoes": lambda df: df["vazio"].tolist() == [True],
    "pautas": lambda df: df.empty,
}


_DERRUBADA = queda_do_keep_alive()

# Um modal por acórdão, para contar os pedidos como nos outros lotes.
_UM_ITEM = {"baixar_modais": {"tipos": ["notas"]}}


def _rota(url: str) -> re.Pattern[str]:
    """O endereço com qualquer query string."""
    return re.compile(re.escape(url) + ".*")


def _responde_vazio(rsps: responses.RequestsMock, metodo: str) -> str:
    verbo, url, corpo, item = _VAZIO[metodo]
    rsps.add(verbo, _rota(url), body=corpo)
    return item


@pytest.mark.parametrize("metodo", list(_LOTES))
@pytest.mark.parametrize("com_pasta", [False, True], ids=["sem-retomada", "com-retomada"])
def test_resposta_vazia_e_pedida_de_novo_na_segunda_rodada(metodo, com_pasta, tmp_path, mocker):
    """Nos três lotes, o vazio da primeira rodada é pedido de novo depois da pausa; continuando, sai sem motivo.

    A tabela mostra o vazio (``vazio=True``, ou sem linha nas pautas), e não
    o ``motivo_falha``; o aviso dos vazios sai à parte do das falhas.
    """
    sleep = mocker.patch("time.sleep")
    kwargs = {**_UM_ITEM.get(metodo, {}), **({"retomada": tmp_path} if com_pasta else {})}
    with responses.RequestsMock() as rsps:
        item = _responde_vazio(rsps, metodo)
        with pytest.warns(UserWarning, match="segunda rodada") as avisos:
            df = _LOTES[metodo](jus.scraper("stm", sleep_time=0), item, **kwargs)
        assert len(rsps.calls) == 2

    assert mocker.call(PAUSA_ANTES_DA_SEGUNDA_RODADA) in sleep.call_args_list
    assert _VAZIO_NA_TABELA[metodo](df)
    if "motivo_falha" in df and not df.empty:
        assert df["motivo_falha"].isna().all()
    assert avisos_de_falha(avisos) == []


@pytest.mark.parametrize("metodo", list(_LOTES))
def test_resposta_vazia_fica_na_pasta_para_a_retomada_pedir_de_novo(metodo, tmp_path, mocker):
    """O vazio vai para o índice da pasta com o motivo interno: a nova chamada com a mesma pasta o pede outra vez."""
    mocker.patch("time.sleep")
    stm = jus.scraper("stm", sleep_time=0)
    kwargs = {"retomada": tmp_path, **_UM_ITEM.get(metodo, {})}
    with responses.RequestsMock() as rsps:
        item = _responde_vazio(rsps, metodo)
        for _ in range(2):
            with pytest.warns(UserWarning, match="segunda rodada"):
                _LOTES[metodo](stm, item, **kwargs)
        assert len(rsps.calls) == 4


@pytest.mark.parametrize("metodo", ["baixar_modais", "movimentacoes"])
def test_conexao_derrubada_pelo_portal_e_pedida_de_novo(metodo, mocker):
    """O portal fecha a conexão ociosa perto de 5 s, a pausa da segunda rodada: o pedido que cai é repetido.

    O ``HTTPScraper`` repete uma vez o GET que cai com a conexão fechada pelo
    servidor; sem isso, o vazio da primeira rodada virava ``conexao``.
    """
    mocker.patch("time.sleep")
    with responses.RequestsMock() as rsps:
        item = _responde_vazio(rsps, metodo)
        verbo, url, corpo, _ = _VAZIO[metodo]
        rsps.replace(verbo, _rota(url), body=_DERRUBADA)
        rsps.add(verbo, _rota(url), body=corpo)
        with pytest.warns(UserWarning, match="segunda rodada") as avisos:
            _LOTES[metodo](jus.scraper("stm", sleep_time=0), item, **_UM_ITEM.get(metodo, {}))
        assert len(rsps.calls) == 3

    assert avisos_de_falha(avisos) == []


def _textos(valor: Any) -> Iterator[str]:
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, dict):
        for item in valor.values():
            yield from _textos(item)
    elif isinstance(valor, (list, tuple)):
        for item in valor:
            yield from _textos(item)


# O fragmento bruto, que fica como o portal o serve.
_COLUNAS_COMO_VIERAM = {"html"}


def test_nenhum_controle_c1_sai_nas_tabelas_dos_samples():
    r"""As aspas e os travessões do windows-1252 (``\x93``, ``\x96``) não saem como controles C1 em método nenhum.

    Lê cada sample de cada método do STM pelo parser dele
    (``tests/schemas/test_output_columns.py::LEITURAS``) e confere que nenhum
    texto da saída muda em :func:`~juscraper.common.texto.traduzir_c1_cp1252`.
    """
    com_c1 = [
        f"{endpoint}/{arquivo}: {coluna}"
        for tribunal, endpoint in LEITURAS
        if tribunal == "stm"
        for arquivo, tabela in resultados_lidos(tribunal, endpoint).items()
        for coluna in tabela.columns
        if coluna not in _COLUNAS_COMO_VIERAM
        and any(traduzir_c1_cp1252(texto) != texto for valor in tabela[coluna] for texto in _textos(valor))
    ]
    assert not com_c1, f"Controles C1 na saída: {com_c1}"
