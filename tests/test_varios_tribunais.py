"""Contrato de ``jus.cjsg`` e ``jus.cjpg``: a busca em vários tribunais numa chamada só.

O ``cjsg`` ou o ``cjpg`` de cada raspador é trocado por um falso: aqui se confere a junção, a
recusa antes de qualquer pedido, a falha parcial, a retomada e ``"todos"``. A orquestração é a
mesma nos dois métodos; o grosso dos testes vai pelo ``cjsg``, e os do ``cjpg`` conferem o que
muda (as colunas comuns, o schema e as mensagens). A junção das tabelas reais, lidas dos samples,
fica em ``tests/test_juncao_dos_samples.py``.
"""
from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.core.exceptions import ColetaParcialError, ExtraAusenteError
from juscraper.core.token_no_navegador import TokenNoNavegadorMixin
from juscraper.utils.varios_tribunais import COLUNAS_COMUNS
from tests._helpers import classe_da_sigla

COLUNAS_CJSG = COLUNAS_COMUNS["cjsg"]
COLUNAS_CJPG = COLUNAS_COMUNS["cjpg"]


def _falsificar(mocker, respostas: dict[str, object], metodo: str = "cjsg") -> dict[str, MagicMock]:
    """Troca o ``metodo`` de cada sigla pela resposta (tabela ou exceção) e devolve os mocks, pela sigla."""
    mocks = {}
    for sigla, resposta in respostas.items():
        efeito = {"side_effect": resposta} if isinstance(resposta, Exception) else {"return_value": resposta}
        mocks[sigla] = mocker.patch.object(classe_da_sigla(sigla), metodo, autospec=True, **efeito)
    return mocks


#: Os raspadores que podem abrir o Chrome da máquina (``TokenNoNavegadorMixin``), que ``"todos"`` deixa para o fim.
GUARDAM_O_CHROME = ["tjms", "tjgo", "tse"]


def _com_o_metodo(metodo: str) -> list[str]:
    """As siglas de ``jus.scraper`` cujo raspador tem o ``metodo``, na ordem de ``"todos"``."""
    siglas = [sigla for sigla in _SCRAPERS if callable(getattr(classe_da_sigla(sigla), metodo, None))]
    return [sigla for sigla in siglas if sigla not in GUARDAM_O_CHROME] + [
        sigla for sigla in siglas if sigla in GUARDAM_O_CHROME
    ]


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

    assert list(df.columns) == [*COLUNAS_CJSG, "cd_acordao"]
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


def test_coluna_tribunal_da_tabela_da_lugar_a_sigla(mocker):
    """A pasta de ``retomada`` do TJRS gravada antes de ``nome_tribunal`` ainda traz ``tribunal``."""
    _falsificar(mocker, {"tjrs": _tabela(["1"], tribunal=["Tribunal de Justiça do RS"])})

    assert jus.cjsg("tjrs", "dano")["tribunal"].tolist() == ["TJRS"]


def test_busca_vazia_devolve_as_colunas_comuns(mocker):
    _falsificar(mocker, {"tjsp": pd.DataFrame(), "tjpr": _tabela([], ementa=[])})

    df = jus.cjsg(["tjsp", "tjpr"], "termo que nao existe")

    assert df.empty
    assert list(df.columns) == list(COLUNAS_CJSG)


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
    assert list(erro.resultado.columns) == list(COLUNAS_CJSG)


def test_falha_de_todos_traz_resultado_vazio(mocker):
    _falsificar(mocker, {"tjsp": RuntimeError("a"), "tjpr": RuntimeError("b")})

    with pytest.raises(ColetaParcialError, match=r"nenhum tribunal deu dados a \.resultado") as info:
        jus.cjsg(["tjsp", "tjpr"], "dano")

    assert info.value.resultado.empty
    assert list(info.value.resultado.columns) == list(COLUNAS_CJSG)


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


# --- jus.cjpg ----------------------------------------------------------------------------------------


def test_cjpg_junta_com_as_colunas_comuns_das_sentencas(mocker):
    mocks = _falsificar(
        mocker,
        {
            "tjsp": _tabela(["1"], inteiro_teor=["SENTENÇA ..."], data_disponibilizacao=[datetime.date(2026, 4, 21)]),
            "tjes": _tabela(["2"], inteiro_teor=["SENTENÇA ..."], dt_juntada=[datetime.date(2024, 10, 15)]),
        },
        metodo="cjpg",
    )

    df = jus.cjpg(["tjsp", "tjes"], "dano moral", paginas=1)

    assert list(df.columns) == [*COLUNAS_CJPG, "data_disponibilizacao", "dt_juntada"]
    assert df["tribunal"].tolist() == ["TJSP", "TJES"]
    assert df["inteiro_teor"].tolist() == ["SENTENÇA ..."] * 2
    assert df["data_julgamento"].tolist() == [pd.NaT] * 2
    assert all(mock.call_args.kwargs == {"paginas": 1} for mock in mocks.values())


def test_cjpg_leva_o_periodo_a_data_que_cada_portal_filtra(mocker):
    filtros = {
        "tjsp": "data_disponibilizacao",
        "tjms": "data_disponibilizacao",
        "tjes": "data_juntada",
        "tjto": "data_julgamento",
        "tjmg": "data_publicacao",
        "trf4": "data_julgamento",
    }
    mocks = _falsificar(mocker, {sigla: _tabela([sigla]) for sigla in filtros}, metodo="cjpg")

    jus.cjpg("todos", "dano moral", data_inicio="01/01/2025", data_fim="31/01/2025")

    assert {sigla: mock.call_args.kwargs for sigla, mock in mocks.items()} == {
        sigla: {f"{filtro}_inicio": "01/01/2025", f"{filtro}_fim": "31/01/2025"} for sigla, filtro in filtros.items()
    }


def test_cjpg_recusa_a_data_com_o_nome_do_periodo_que_a_chamada_recebeu():
    with pytest.raises(ValueError, match=r"'data_inicio'.*posterior a 'data_fim'") as erro:
        jus.cjpg(["tjsp", "tjes", "tjto", "tjmg"], "dano", data_inicio="02/01/2025", data_fim="01/01/2025")

    assert not re.search("data_(julgamento|publicacao|disponibilizacao|juntada)", str(erro.value))


@pytest.mark.parametrize(
    ("tribunais", "mensagem"),
    [
        (["tjrj"], r"^jus\.cjpg\(\): TJRJ não tem cjpg\.$"),
        (["stf"], r"^jus\.cjpg\(\): STF não tem cjpg\.$"),
    ],
)
def test_cjpg_recusa_o_tribunal_sem_cjpg(tribunais, mensagem):
    with responses.RequestsMock() as rsps, pytest.raises(ValueError, match=mensagem):
        jus.cjpg(tribunais, "dano")

    assert not rsps.calls


def test_cjpg_confere_a_chamada_no_schema_do_cjpg(mocker):
    """O eSAJ recusa a busca de sentenças sem termo e sem data; o TJES, primeiro da lista, não é chamado."""
    mocks = _falsificar(mocker, {"tjes": _tabela([]), "tjsp": _tabela([])}, metodo="cjpg")

    with pytest.raises(ValueError, match=r"^jus\.cjpg\(\): a chamada foi recusada antes de qualquer pedido") as erro:
        jus.cjpg(["tjes", "tjsp"], "")

    assert "- TJSP:" in str(erro.value)
    assert not mocks["tjes"].called


def test_cjpg_falha_parcial_diz_o_metodo(mocker):
    falha = RuntimeError("portal fora do ar")
    _falsificar(mocker, {"tjto": _tabela(["1"]), "tjms": falha}, metodo="cjpg")

    with pytest.raises(ColetaParcialError, match=r"^jus\.cjpg\(\): falhou TJMS") as info:
        jus.cjpg(["tjto", "tjms"], "dano")

    assert "jus.cjpg(): falha no TJMS." in falha.__notes__
    assert list(info.value.resultado.columns) == list(COLUNAS_CJPG)


@pytest.mark.parametrize("nome", ["data_julgamento_inicio", "data_publicacao_inicio"])
def test_filtro_que_o_cjpg_nao_tem_e_recusado(nome):
    filtro: dict[str, Any] = {nome: "01/01/2025"}
    with pytest.raises(TypeError, match=nome):
        jus.cjpg(["tjsp"], "dano", **filtro)


# --- "todos" -----------------------------------------------------------------------------------------


def test_guardam_o_chrome_os_raspadores_do_mixin():
    assert [sigla for sigla in _SCRAPERS if issubclass(classe_da_sigla(sigla), TokenNoNavegadorMixin)] == (
        GUARDAM_O_CHROME
    )


@pytest.mark.parametrize("metodo", ["cjsg", "cjpg"])
def test_todos_busca_em_todo_raspador_com_o_metodo_com_o_chrome_no_fim(mocker, metodo):
    siglas = _com_o_metodo(metodo)
    mocks = _falsificar(mocker, {sigla: _tabela([sigla]) for sigla in siglas}, metodo=metodo)

    df = getattr(jus, metodo)(" Todos ", "dano")

    assert df["tribunal"].tolist() == [sigla.upper() for sigla in siglas]
    assert all(mock.call_count == 1 for mock in mocks.values())


def test_todos_do_cjpg_sao_os_tribunais_com_sentencas():
    assert _com_o_metodo("cjpg") == ["tjsp", "tjes", "tjto", "tjmg", "trf4", "tjms"]


def test_todos_nao_cria_o_raspador_que_nao_vai_buscar(mocker):
    """O raspador sem o método (os agregadores, que leem token no construtor) nem é criado."""
    com_o_metodo = _com_o_metodo("cjpg")
    _falsificar(mocker, {sigla: _tabela([sigla]) for sigla in com_o_metodo}, metodo="cjpg")
    for sigla in _SCRAPERS:
        if sigla not in com_o_metodo:
            mocker.patch.object(classe_da_sigla(sigla), "__init__", side_effect=AssertionError(f"{sigla} criado"))

    assert jus.cjpg("todos", "dano")["tribunal"].tolist() == [sigla.upper() for sigla in com_o_metodo]


def test_todos_deixa_de_fora_com_aviso_o_tribunal_sem_o_filtro(mocker):
    siglas = _com_o_metodo("cjsg")
    mocks = _falsificar(mocker, {sigla: _tabela([sigla]) for sigla in siglas})
    de_fora = ["tjba", "tjmt", "tjpi", "tjrj", "tjgo", "tjes"]  # o TJES só filtra o julgamento nas bases antigas

    aviso = (
        r"jus\.cjsg\('todos'\): ficam de fora os tribunais sem o filtro: "
        r"data_julgamento_inicio \(TJBA, TJMT, TJPI, TJRJ, TJGO\)\.$"
    )
    with pytest.warns(UserWarning, match=aviso), pytest.warns(UserWarning, match="recusam a chamada:\n- TJES:"):
        df = jus.cjsg("todos", "dano", data_julgamento_inicio="01/01/2025")

    assert df["tribunal"].tolist() == [sigla.upper() for sigla in siglas if sigla not in de_fora]
    assert not any(mocks[sigla].called for sigla in de_fora)


def test_todos_dentro_da_lista_e_recusado():
    with pytest.raises(ValueError, match=r"'todos' vale sozinho, em texto"):
        jus.cjsg(["tjsp", "todos"], "dano")


def test_todos_deixa_de_fora_com_aviso_o_tribunal_cujo_schema_recusa(mocker):
    """O eSAJ recusa a busca de sentenças sem termo e sem data; o TJES, o TJTO e o TRF4 a aceitam."""
    mocks = _falsificar(mocker, {sigla: _tabela([sigla]) for sigla in _com_o_metodo("cjpg")}, metodo="cjpg")

    aviso = r"^jus\.cjpg\('todos'\): ficam de fora os tribunais que recusam a chamada:\n- TJSP:"
    with pytest.warns(UserWarning, match=aviso):
        df = jus.cjpg("todos", "")

    assert df["tribunal"].tolist() == ["TJES", "TJTO", "TRF4"]
    assert not mocks["tjsp"].called
    assert not mocks["tjms"].called


def test_todos_que_nenhum_tribunal_aceita_e_recusado(mocker):
    mocks = _falsificar(mocker, {sigla: _tabela([sigla]) for sigla in _com_o_metodo("cjpg")}, metodo="cjpg")

    with pytest.raises(ValueError, match=r"^jus\.cjpg\(\): a chamada foi recusada antes de qualquer pedido"):
        jus.cjpg("todos", "dano", data_inicio="02/01/2025", data_fim="01/01/2025")

    assert not any(mock.called for mock in mocks.values())
