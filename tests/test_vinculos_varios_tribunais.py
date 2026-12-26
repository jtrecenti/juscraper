"""Contrato de ``jus.vinculos``: cada número no ``vinculos`` do tribunal dele, e todo número na tabela.

O ``vinculos`` de cada raspador é trocado por um falso, com as linhas que ele daria; o último teste roda os
raspadores de verdade sobre os samples. O roteamento, comum a ``jus.cpopg`` e ``jus.cposg``, está em
``tests/test_processos_varios_tribunais.py``.
"""
from __future__ import annotations

import datetime
import inspect
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.common.cnj import TRIBUNAL_DO_SEGMENTO, cnj_formatado
from juscraper.core.exceptions import ColetaParcialError
from juscraper.schemas import OutputVinculos
from juscraper.utils.processos_em_varios import rotear
from juscraper.utils.vinculos import tabela_de_vinculos
from tests._esaj._cpopg_familia_contract import registrar_busca
from tests._helpers import classe_da_sigla, load_sample_bytes, valores_das_linhas
from tests._trf._vinculos import DERIVADO, PRINCIPAL, registrar_portal
from tests.tjmg._helpers import MULTI, RESULTADO_URL, add_captcha_cposg, add_cposg
from tests.tjsp._cposg_contract import registrar_busca_do_cposg

COM_VINCULOS = {
    "TJAC", "TJAL", "TJAM", "TJCE", "TJMS", "TJSP", "TJMG", "TJPE", "TRF1", "TRF3", "TRF5", "TRF6",
}

TJSP = "1000149-71.2024.8.26.0346"
TJSP_2 = "0000607-71.2011.8.26.0246"
TRF5 = "0800123-45.2023.4.05.8300"
TRT2 = "0000001-00.2024.5.02.0001"
TJRS = "0000001-00.2024.8.21.0001"
OUTRO = "0000586-95.2025.8.26.0346"
RESUMO = ["id_cnj", "tribunal", "fonte", "situacao", "motivo_falha"]


def _linha(cnj: str, tribunal: str, fonte: str, **colunas: object) -> dict[str, Any]:
    return {"id_cnj": cnj_formatado(cnj), "tribunal": tribunal, "fonte": fonte, "situacao": "nao_informado", **colunas}


def _tjsp(cnjs: list[str]) -> pd.DataFrame:
    """Um cumprimento no 1º grau e o número ausente do 2º."""
    return tabela_de_vinculos([
        linha
        for cnj in cnjs
        for linha in (
            _linha(cnj, "TJSP", "cpopg", situacao="vinculado", sentido="derivado", tipo="cumprimento",
                   processo_vinculado=OUTRO, data="02/01/2025"),
            _linha(cnj, "TJSP", "cposg", motivo_falha="nao_encontrado"),
        )
    ])


def _trf5(cnjs: list[str]) -> pd.DataFrame:
    return tabela_de_vinculos([_linha(cnj, "TRF5", "cpopg") for cnj in cnjs])


def _falsificar(mocker, respostas: dict[str, Callable[[list[str]], pd.DataFrame] | Exception]) -> dict[str, Any]:
    """Troca o ``vinculos`` de cada sigla pela função dos números (ou pela exceção) e devolve os mocks."""
    def efeito(resposta: Any) -> Any:
        return resposta if isinstance(resposta, Exception) else lambda _self, cnjs, **_kwargs: resposta(cnjs)

    return {
        sigla: mocker.patch.object(classe_da_sigla(sigla), "vinculos", autospec=True, side_effect=efeito(resposta))
        for sigla, resposta in respostas.items()
    }


def test_todo_tribunal_vai_ao_vinculos_dele_ou_sai_sem_consulta():
    numeros = [f"0000001-00.2024.{segmento}.{tribunal}.0001" for segmento, tribunal in TRIBUNAL_DO_SEGMENTO]

    roteamento = rotear(jus.scraper, "vinculos", numeros)

    assert set(roteamento.raspadores) == COM_VINCULOS
    sem = {p.tribunal for p in roteamento.pedidos if p.motivo_falha == "sem_consulta"}
    assert sem == set(TRIBUNAL_DO_SEGMENTO.values()) - COM_VINCULOS


def test_todo_raspador_com_vinculos_entra_no_roteamento_com_a_mesma_assinatura():
    metodo = "vinculos"
    com_o_metodo = {sigla for sigla in _SCRAPERS if hasattr(classe_da_sigla(sigla), metodo)}

    assert {sigla.upper() for sigla in com_o_metodo} == COM_VINCULOS
    for sigla in com_o_metodo:
        parametros = inspect.signature(getattr(classe_da_sigla(sigla), metodo)).parameters
        assert {"processos", "retomada"} <= set(parametros), sigla


def test_numeros_misturados_todo_numero_na_tabela_na_ordem_dos_pedidos(mocker):
    mocks = _falsificar(mocker, {"tjsp": _tjsp, "trf5": _trf5})
    pedidos: list[Any] = [TJSP, TRF5, "abc", TRT2, TJSP_2.replace("-", "").replace(".", ""), TJRS, None, ["x"], TJSP]

    aviso = r"jus.vinculos\(\): números sem pedido: 3 inválido.*TRT2.*vinculos do TJRS.*situacao nao_informado"
    with pytest.warns(UserWarning, match=aviso):
        df = jus.vinculos(pedidos)

    assert mocks["tjsp"].call_args.args[1] == ["10001497120248260346", "00006077120118260246"]
    assert mocks["tjsp"].call_args.kwargs == {}
    assert mocks["trf5"].call_args.args[1] == ["08001234520234058300"]
    assert list(df.columns) == list(OutputVinculos.model_fields)
    assert valores_das_linhas(df, RESUMO) == [
        [TJSP, "TJSP", "cpopg", "vinculado", None],
        [TJSP, "TJSP", "cposg", "nao_informado", "nao_encontrado"],
        [TRF5, "TRF5", "cpopg", "nao_informado", None],
        ["abc", None, None, "nao_informado", "entrada_invalida"],
        [TRT2, "TRT2", None, "nao_informado", "sem_consulta"],
        [TJSP_2, "TJSP", "cpopg", "vinculado", None],
        [TJSP_2, "TJSP", "cposg", "nao_informado", "nao_encontrado"],
        [TJRS, "TJRS", None, "nao_informado", "sem_consulta"],
        [None, None, None, "nao_informado", "entrada_invalida"],
        [["x"], None, None, "nao_informado", "entrada_invalida"],
    ]
    assert df["data"].iloc[0] == datetime.date(2025, 1, 2)
    assert df["data"].iloc[1] is pd.NaT


def test_so_numeros_sem_consulta_da_a_tabela_sem_pedido():
    with pytest.warns(UserWarning, match="números sem pedido: 1 do TRT2"):
        df = jus.vinculos(TRT2)

    assert list(df.columns) == list(OutputVinculos.model_fields)
    assert valores_das_linhas(df, RESUMO) == [[TRT2, "TRT2", None, "nao_informado", "sem_consulta"]]


def test_lista_vazia_da_a_tabela_vazia_com_as_colunas():
    df = jus.vinculos([])

    assert df.empty
    assert list(df.columns) == list(OutputVinculos.model_fields)


def test_falha_de_um_tribunal_nao_descarta_os_outros(mocker):
    _falsificar(mocker, {"tjsp": requests.ConnectionError("caiu"), "trf5": _trf5})

    with pytest.raises(ColetaParcialError, match=r"jus.vinculos\(\): falhou TJSP.*completos: TRF5") as erro:
        jus.vinculos([TJSP, TRF5])

    assert valores_das_linhas(erro.value.resultado, RESUMO) == [
        [TJSP, "TJSP", None, "nao_informado", "conexao"],
        [TRF5, "TRF5", "cpopg", "nao_informado", None],
    ]
    assert "jus.vinculos(): falha no TJSP." in erro.value.falhas[0][2].__notes__


def _parcial(resultado: pd.DataFrame, causa: Exception) -> ColetaParcialError:
    parcial = ColetaParcialError("parou", resultado=resultado, falhas=[])
    parcial.__cause__ = causa
    return parcial


@pytest.mark.parametrize(
    ("primeiro_grau", "segundo_grau", "esperado"),
    [
        # O 1º grau cai inteiro, com o 2º completo.
        (requests.ConnectionError("caiu"), None, [
            [TJSP, "cpopg", "conexao"], [TJSP, "cposg", "nao_encontrado"],
            [TJSP_2, "cpopg", "conexao"], [TJSP_2, "cposg", "nao_encontrado"],
        ]),
        # O 2º para depois do primeiro número.
        (None, requests.Timeout("lento"), [
            [TJSP, "cpopg", None], [TJSP, "cposg", "nao_encontrado"],
            [TJSP_2, "cpopg", None], [TJSP_2, "cposg", "timeout"],
        ]),
        # Os dois param, cada um pelo seu motivo.
        (requests.ConnectionError("caiu"), requests.Timeout("lento"), [
            [TJSP, "cpopg", "conexao"], [TJSP, "cposg", "nao_encontrado"],
            [TJSP_2, "cpopg", "conexao"], [TJSP_2, "cposg", "timeout"],
        ]),
    ],
    ids=["o-1o-cai-inteiro", "o-2o-para-no-meio", "os-dois"],
)
def test_grau_que_parou_sai_em_cada_numero_com_o_motivo_dele(mocker, primeiro_grau, segundo_grau, esperado):
    tabela = _tjsp([TJSP, TJSP_2])
    do_primeiro = tabela[tabela["fonte"] == "cpopg"]
    do_segundo = tabela[tabela["fonte"] == "cposg"]
    mocker.patch.object(
        classe_da_sigla("tjsp"), "_vinculos_do_cpopg", side_effect=primeiro_grau, return_value=do_primeiro
    )
    mocker.patch.object(
        classe_da_sigla("tjsp"), "_vinculos_do_cposg", return_value=do_segundo,
        side_effect=segundo_grau and _parcial(do_segundo.iloc[:1], segundo_grau),
    )

    with pytest.raises(ColetaParcialError, match="o parcial de TJSP") as erro:
        jus.vinculos([TJSP, TJSP_2])

    assert valores_das_linhas(erro.value.resultado, ["id_cnj", "fonte", "motivo_falha"]) == esperado


def test_numero_que_falta_no_parcial_sai_com_o_motivo_da_falha(mocker):
    parcial = _parcial(_trf5([TRF5]), requests.ConnectionError("caiu"))
    _falsificar(mocker, {"trf5": parcial})
    outro = PRINCIPAL["trf5"]

    with pytest.raises(ColetaParcialError) as erro:
        jus.vinculos([outro, TRF5])

    assert valores_das_linhas(erro.value.resultado, RESUMO) == [
        [outro, "TRF5", None, "nao_informado", "conexao"],
        [TRF5, "TRF5", "cpopg", "nao_informado", None],
    ]


def test_parcial_que_nao_pode_ser_lido_deixa_os_numeros_com_o_motivo(mocker):
    def ler() -> pd.DataFrame:
        raise FileNotFoundError("a pasta foi apagada")

    _falsificar(mocker, {"tjsp": ColetaParcialError("parou", resultado=ler, falhas=[]), "trf5": _trf5})

    with pytest.raises(ColetaParcialError) as erro:
        jus.vinculos([TJSP, TRF5])

    assert valores_das_linhas(erro.value.resultado, RESUMO) == [
        [TJSP, "TJSP", None, "nao_informado", "resposta_inesperada"],
        [TRF5, "TRF5", "cpopg", "nao_informado", None],
    ]


def test_retomada_numa_subpasta_por_tribunal(mocker, tmp_path: Path):
    mocks = _falsificar(mocker, {"tjsp": _tjsp, "trf5": _trf5})

    jus.vinculos([TJSP, TRF5], retomada=tmp_path)

    assert {sigla: mock.call_args.kwargs for sigla, mock in mocks.items()} == {
        sigla: {"retomada": tmp_path / sigla} for sigla in ("tjsp", "trf5")
    }


@pytest.mark.parametrize("processos", [pd.DataFrame({"cnj": [TJSP]}), {"cnj": TJSP}, 123])
def test_processos_que_nao_e_numero_nem_colecao(processos):
    with pytest.raises(TypeError, match=r"jus.vinculos\(\): 'processos' recebe um número CNJ"):
        jus.vinculos(processos)


@pytest.mark.usefixtures("pausas")
@responses.activate
def test_raspadores_de_verdade_sobre_os_samples(tmp_path: Path):
    """Três famílias numa chamada, com ``retomada``: a segunda chamada dá a mesma tabela sem pedir nada."""
    registrar_busca("tjsp", TJSP, "cpopg/search.html")
    registrar_busca_do_cposg(TJSP, load_sample_bytes("tjsp", "cposg/search_sem_informacoes.html"))
    registrar_portal("trf5")
    add_captcha_cposg()
    add_cposg(RESULTADO_URL, MULTI, "resultado_multi")
    pedidos = [MULTI, PRINCIPAL["trf5"], TJSP, TJRS]

    with pytest.warns(UserWarning, match="números sem pedido: 1 do TJRS"):
        df = jus.vinculos(pedidos, retomada=tmp_path)
    feitos = len(responses.calls)
    with pytest.warns(UserWarning, match="números sem pedido: 1 do TJRS"):
        repetida = jus.vinculos(pedidos, retomada=tmp_path)

    assert list(dict.fromkeys(df["id_cnj"])) == [cnj_formatado(numero) for numero in pedidos]
    assert list(df.columns) == list(OutputVinculos.model_fields)
    assert valores_das_linhas(df, ["tribunal", "fonte", "situacao", "sentido", "tipo", "motivo_falha"]) == [
        ["TJMG", "cposg", "vinculado", "derivado", "recurso", None],
        ["TJMG", "cposg", "vinculado", "derivado", "recurso", None],
        ["TRF5", "cpopg", "vinculado", "derivado", "outro", None],
        ["TJSP", "cpopg", "vinculado", "derivado", "cumprimento", None],
        ["TJSP", "cpopg", "vinculado", "derivado", "cumprimento", None],
        ["TJSP", "cposg", "nao_informado", None, None, "nao_encontrado"],
        ["TJRS", None, "nao_informado", None, None, "sem_consulta"],
    ]
    assert df["processo_vinculado"].iloc[2] == DERIVADO["trf5"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["tjmg", "tjsp", "trf5"]
    pd.testing.assert_frame_equal(repetida, df)
    assert len(responses.calls) == feitos
