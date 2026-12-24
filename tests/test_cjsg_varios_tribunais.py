"""Contrato de ``jus.cjsg``: a busca em vários tribunais numa chamada só.

O ``cjsg`` de cada raspador é trocado por um falso: aqui se confere a junção, a
recusa antes de qualquer pedido, a falha parcial e a retomada. A junção das tabelas
reais, lidas dos samples, fica em ``tests/test_cjsg_juncao_dos_samples.py``.
"""
from __future__ import annotations

import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, ExtraAusenteError
from juscraper.utils.varios_tribunais import COLUNAS_COMUNS
from tests._helpers import classe_da_sigla


def _falsificar(mocker, respostas: dict[str, object]) -> dict[str, MagicMock]:
    """Troca o ``cjsg`` de cada sigla pela resposta (tabela ou exceção) e devolve os mocks, pela sigla."""
    mocks = {}
    for sigla, resposta in respostas.items():
        efeito = {"side_effect": resposta} if isinstance(resposta, Exception) else {"return_value": resposta}
        mocks[sigla] = mocker.patch.object(classe_da_sigla(sigla), "cjsg", autospec=True, **efeito)
    return mocks


def _tabela(processos: list[str], **colunas: list[object]) -> pd.DataFrame:
    return pd.DataFrame({"processo": processos, **colunas})


def test_coluna_tribunal_e_comuns_na_frente(mocker):
    _falsificar(
        mocker,
        {
            "tjsp": _tabela(["1"], relator=["A"], cd_acordao=["9"]),
            "tjrj": _tabela(["2", "3"], data_julgamento=[datetime.date(2025, 1, 2), None]),
        },
    )

    df = jus.cjsg(["tjsp", "tjrj"], "dano moral")

    assert list(df.columns) == [*COLUNAS_COMUNS, "cd_acordao"]
    assert df["tribunal"].tolist() == ["TJSP", "TJRJ", "TJRJ"]
    assert df["processo"].tolist() == ["1", "2", "3"]
    # O ausente sai como na saída de cada raspador: ``None`` no texto, ``NaT`` na data.
    assert df["cd_acordao"].tolist() == ["9", None, None]
    assert df["data_julgamento"].tolist()[0] is pd.NaT
    assert df["data_publicacao"].tolist() == [pd.NaT] * 3
    assert df["classe"].tolist() == [None] * 3


def test_um_tribunal_por_vez_na_ordem_pedida_com_os_mesmos_parametros(mocker):
    ordem: list[str] = []

    def anotar(sigla: str) -> MagicMock:
        def cjsg(*_args: object, **_kwargs: object) -> pd.DataFrame:
            ordem.append(sigla)
            return _tabela([])

        mock: MagicMock = mocker.patch.object(classe_da_sigla(sigla), "cjsg", autospec=True, side_effect=cjsg)
        return mock

    mocks = {sigla: anotar(sigla) for sigla in ("tjpr", "tjsc")}

    jus.cjsg(["TJSC", "tjpr", "tjsc"], "dano", paginas=2, data_julgamento_inicio="01/01/2025")

    assert ordem == ["tjsc", "tjpr"]
    for mock in mocks.values():
        _, pesquisa = mock.call_args.args
        assert pesquisa == "dano"
        # Sem ``retomada``, nenhuma pasta vai ao tribunal.
        assert mock.call_args.kwargs == {"paginas": 2, "data_julgamento_inicio": "01/01/2025"}


def test_sigla_em_texto_e_nome_tribunal_do_tjrs(mocker):
    _falsificar(mocker, {"tjrs": _tabela(["1"], nome_tribunal=["Tribunal de Justiça do RS"])})

    df = jus.cjsg("tjrs", "dano")  # uma sigla só, em texto

    assert df["tribunal"].tolist() == ["TJRS"]
    assert df["nome_tribunal"].tolist() == ["Tribunal de Justiça do RS"]


@pytest.mark.parametrize(
    ("colunas", "nomes"),
    [
        ({"tribunal": ["RS antigo", "RS antigo"]}, ["RS antigo", "RS antigo"]),
        ({"tribunal": ["RS antigo", None], "nome_tribunal": [None, "RS novo"]}, ["RS antigo", "RS novo"]),
    ],
    ids=["so_paginas_antigas", "paginas_antigas_e_novas"],
)
def test_tribunal_da_pasta_antiga_do_tjrs_passa_a_nome_tribunal(mocker, colunas, nomes):
    """A pasta de ``retomada`` gravada antes de ``nome_tribunal`` traz ``tribunal`` com o nome por extenso."""
    _falsificar(mocker, {"tjrs": _tabela(["1", "2"], **colunas)})

    df = jus.cjsg("tjrs", "dano")

    assert df["tribunal"].tolist() == ["TJRS", "TJRS"]
    assert list(df.columns).count("tribunal") == 1
    assert df["nome_tribunal"].tolist() == nomes


def test_busca_vazia_devolve_as_colunas_comuns(mocker):
    _falsificar(mocker, {"tjsp": pd.DataFrame(), "tjpr": _tabela([], ementa=[])})

    df = jus.cjsg(["tjsp", "tjpr"], "termo que nao existe")

    assert df.empty
    assert list(df.columns) == list(COLUNAS_COMUNS)


def test_busca_vazia_num_tribunal_nao_muda_as_linhas_dos_outros(mocker):
    _falsificar(mocker, {"tjsp": pd.DataFrame(), "tjpr": _tabela(["1"], ementa=["e"])})

    df = jus.cjsg(["tjsp", "tjpr"], "dano")

    assert df["tribunal"].tolist() == ["TJPR"]
    assert df["ementa"].tolist() == ["e"]


@pytest.mark.parametrize(
    ("filtros", "falta"),
    [
        ({"data_julgamento_inicio": "01/01/2025"}, "data_julgamento_inicio (TJBA, TJGO, TJMT, TJRJ)"),
        ({"data_publicacao_fim": "31/01/2025"}, "data_publicacao_fim (TJSP"),
    ],
)
def test_filtro_que_algum_tribunal_nao_tem_e_recusado_antes_da_rede(mocker, filtros, falta):
    siglas = ["tjsp", "tjba", "tjgo", "tjmt", "tjrj", "tjpr"]
    mocks = _falsificar(mocker, dict.fromkeys(siglas, _tabela([])))

    with responses.RequestsMock() as rsps, pytest.raises(ValueError, match=r"nenhum pedido foi feito") as erro:
        jus.cjsg(siglas, "dano", **filtros)

    assert falta in str(erro.value)
    assert not rsps.calls
    assert not any(mock.called for mock in mocks.values())


def test_recusa_do_schema_de_um_tribunal_sai_antes_do_primeiro(mocker):
    """O TJPI exige o termo; o TJSP, primeiro da lista, não chega a ser chamado."""
    mocks = _falsificar(mocker, {"tjsp": _tabela([]), "tjpi": _tabela([])})

    with responses.RequestsMock() as rsps, pytest.raises(ValueError, match=r"antes de qualquer pedido") as erro:
        jus.cjsg(["tjsp", "tjpi"], "   ")

    assert "- TJPI:" in str(erro.value)
    assert "- TJSP:" not in str(erro.value)
    assert not rsps.calls
    assert not mocks["tjsp"].called


def test_recusas_de_varios_tribunais_saem_juntas(mocker):
    _falsificar(mocker, {"tjsp": _tabela([]), "tjpr": _tabela([])})

    with pytest.raises(ValueError, match=r"antes de qualquer pedido") as erro:
        jus.cjsg(["tjsp", "tjpr"], "dano", data_julgamento_inicio="02/01/2025", data_julgamento_fim="01/01/2025")

    assert "- TJSP:" in str(erro.value)
    assert "- TJPR:" in str(erro.value)


@pytest.mark.parametrize(
    ("tribunais", "erro", "mensagem"),
    [
        (["stf"], ValueError, r"STF não tem cjsg\. .*listar_decisoes"),
        (["datajud"], ValueError, r"DATAJUD não tem cjsg\.$"),
        (["tjxx"], ValueError, r"'tjxx' not supported"),
        (["tjap"], ValueError, r"não tem mais raspador do TJAP"),
        ([], TypeError, r"ao menos um tribunal"),
        ([1], TypeError, r"siglas em texto"),
    ],
)
def test_tribunal_sem_cjsg_ou_desconhecido_e_recusado(tribunais, erro, mensagem):
    with responses.RequestsMock() as rsps, pytest.raises(erro, match=mensagem):
        jus.cjsg(tribunais, "dano")

    assert not rsps.calls


def test_falha_de_um_tribunal_nao_descarta_os_outros(mocker):
    falha = RuntimeError("portal fora do ar")
    parcial = ColetaParcialError(
        "faltaram páginas", resultado=_tabela(["p"]), falhas=[(None, None, RuntimeError("página 3"))]
    )
    mocks = _falsificar(
        mocker,
        {"tjsp": _tabela(["1"]), "tjrj": falha, "tjpr": parcial, "tjsc": _tabela(["2"])},
    )

    mensagem = r"falhou TJRJ: RuntimeError\('portal fora do ar'\); TJPR: ColetaParcialError"
    with pytest.raises(ColetaParcialError, match=mensagem) as info:
        jus.cjsg(["tjsp", "tjrj", "tjpr", "tjsc"], "dano")

    erro = info.value
    assert mocks["tjsc"].called
    assert erro.__cause__ is falha
    assert [excecao for _, _, excecao in erro.falhas] == [falha, parcial]
    assert "jus.cjsg(): falha no TJRJ." in falha.__notes__
    assert "completos: TJSP, TJSC e o parcial de TJPR" in str(erro)
    assert erro.resultado["tribunal"].tolist() == ["TJSP", "TJPR", "TJSC"]
    assert erro.resultado["processo"].tolist() == ["1", "p", "2"]
    assert list(erro.resultado.columns) == list(COLUNAS_COMUNS)


def test_falha_de_todos_traz_resultado_vazio(mocker):
    _falsificar(mocker, {"tjsp": RuntimeError("a"), "tjpr": RuntimeError("b")})

    with pytest.raises(ColetaParcialError, match=r"\.resultado vem vazio") as info:
        jus.cjsg(["tjsp", "tjpr"], "dano")

    assert info.value.resultado.empty
    assert list(info.value.resultado.columns) == list(COLUNAS_COMUNS)


def test_retomada_em_subpasta_por_tribunal(mocker, tmp_path):
    mocks = _falsificar(mocker, {"tjsp": _tabela(["1"]), "tjpr": RuntimeError("caiu")})

    dica = r"Repetida com a mesma retomada, a chamada baixa só o que falta\.$"
    with pytest.raises(ColetaParcialError, match=dica):
        jus.cjsg(["tjsp", "tjpr"], "dano", retomada=tmp_path)

    assert mocks["tjsp"].call_args.kwargs["retomada"] == Path(tmp_path) / "tjsp"
    assert mocks["tjpr"].call_args.kwargs["retomada"] == Path(tmp_path) / "tjpr"


def test_filtro_fora_dos_comuns_e_recusado():
    with pytest.raises(TypeError, match=r"classe"):
        jus.cjsg(["tjsp"], "dano", classe="Apelação")  # type: ignore[call-arg]  # o teste é a recusa


def test_falha_que_repetir_nao_resolve_nao_manda_repetir(mocker, tmp_path):
    sem_extra = ExtraAusenteError("playwright", "navegador", uso="o token do Turnstile")
    _falsificar(mocker, {"tjsp": _tabela(["1"]), "tjgo": sem_extra})

    with pytest.raises(ColetaParcialError) as info:
        jus.cjsg(["tjsp", "tjgo"], "dano", retomada=tmp_path)

    assert str(info.value).endswith("A falha de TJGO não se resolve repetindo a mesma chamada.")
    assert "mesma retomada" not in str(info.value)


def test_parcial_que_nao_se_le_nao_leva_os_outros(mocker):
    def ler() -> pd.DataFrame:
        raise FileNotFoundError("pasta apagada")

    parcial = ColetaParcialError("faltaram páginas", resultado=ler, falhas=[(None, None, RuntimeError("p3"))])
    _falsificar(mocker, {"tjsp": _tabela(["1"]), "tjpr": parcial})

    with pytest.raises(ColetaParcialError) as info:
        jus.cjsg(["tjsp", "tjpr"], "dano")

    assert info.value.resultado["tribunal"].tolist() == ["TJSP"]
    assert any("o parcial deste tribunal não pôde ser lido" in nota for nota in parcial.__notes__)


def test_fecha_o_raspador_que_guarda_o_chrome_ao_fim_da_vez_dele(mocker):
    _falsificar(mocker, {"tjgo": _tabela(["1"]), "tse": RuntimeError("caiu")})
    fechados = [mocker.patch.object(classe_da_sigla(sigla), "close", autospec=True) for sigla in ("tjgo", "tse")]

    with pytest.raises(ColetaParcialError):
        jus.cjsg(["tjgo", "tse"], "dano")

    assert all(fechar.call_count == 1 for fechar in fechados)
