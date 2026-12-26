"""Contratos do laço comum dos downloads em lote (``juscraper.utils.lote``)."""
import dataclasses
import logging
import sys

import pandas as pd
import pytest

from juscraper.core.download import ErroDeGravacaoError, gravar_arquivo
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, ErroComMotivo
from juscraper.schemas import RetomadaMixin
from juscraper.utils.lote import DownloadEmLote, baixar_em_lote, impressao_das_linhas, rotulo_da_linha
from juscraper.utils.pagination import Chamada

LOTE = DownloadEmLote(
    origem="tabela",
    colunas=("codigo",),
    coluna_caminho="caminho",
    descricao="download(s)",
    logger=logging.getLogger("juscraper.teste"),
    rotulo=lambda linha: str(linha.codigo),
)
CHAMADA = Chamada("TJXX", "Raspador.baixar")


def _baixar(erros: dict[int, Exception], pedidos: list[int]):
    def baixar(linha):
        pedidos.append(linha.codigo)
        if linha.codigo in erros:
            raise erros[linha.codigo]
        return f"/pasta/{linha.codigo}.pdf"

    return baixar


@pytest.mark.parametrize(
    ("erro", "motivo"),
    [
        (ErroDeGravacaoError(28, "No space left on device", "/pasta/2.pdf"), "erro_de_gravacao"),
        (
            BotChallengeBlockedError("TJSP", "https://esaj.tjsp.jus.br/cposg/show.do", bot_manager="Akamai"),
            "bloqueio_anti_bot",
        ),
    ],
)
def test_falha_que_se_repete_vira_linha_e_encerra_o_lote(erro, motivo):
    pedidos: list[int] = []
    tabela = pd.DataFrame({"codigo": [1, 2, 3]})

    with pytest.warns(UserWarning, match=rf"2 download\(s\) falharam.*2: {motivo}"):
        df = baixar_em_lote(tabela, _baixar({2: erro}, pedidos), LOTE, CHAMADA)

    # O que já foi baixado fica; a linha depois da falha não é pedida.
    # Sem o embrulho do método público, o ausente da coluna de texto fica como o pandas o põe.
    assert df["caminho"].iloc[0] == "/pasta/1.pdf"
    assert df["caminho"].iloc[1:].isna().all()
    assert pd.isna(df["motivo_falha"].iloc[0])
    assert df["motivo_falha"].iloc[1:].tolist() == [motivo] * 2
    assert pedidos == [1, 2]


def test_pagina_inesperada_vira_linha_resposta_inesperada_e_o_lote_segue():
    pedidos: list[int] = []
    erro = PaginaInesperadaError("show.do devolveu a página de erro", tribunal="TJSP", etapa="show.do")

    with pytest.warns(UserWarning, match=r"Raspador\.baixar: 1 download\(s\) falharam.*2: resposta_inesperada"):
        df = baixar_em_lote(pd.DataFrame({"codigo": [1, 2, 3]}), _baixar({2: erro}, pedidos), LOTE, CHAMADA)

    assert df["caminho"].isna().tolist() == [False, True, False]
    assert df["caminho"].iloc[2] == "/pasta/3.pdf"
    assert df["motivo_falha"].iloc[1] == "resposta_inesperada"
    assert df["motivo_falha"].take([0, 2]).isna().all()
    assert pedidos == [1, 2, 3]


class _ErroDeOutraArea(ErroComMotivo):
    """Exceção com motivo que nenhum lote nomeia."""

    motivo = MOTIVO_NAO_ENCONTRADO


def test_excecao_com_motivo_vira_linha_com_o_motivo_da_classe_e_o_lote_segue():
    """Sem lista por lote: toda ``ErroComMotivo`` vira linha com o ``motivo`` da classe.

    Vale para todo lote, porque a captura é a constante ``_FALHAS_DA_LINHA`` e
    nenhum campo de ``DownloadEmLote`` a muda.
    """
    pedidos: list[int] = []

    with pytest.warns(UserWarning, match=r"1 download\(s\) falharam.*2: nao_encontrado"):
        df = baixar_em_lote(
            pd.DataFrame({"codigo": [1, 2, 3]}), _baixar({2: _ErroDeOutraArea("x")}, pedidos), LOTE, CHAMADA
        )

    assert df["motivo_falha"].iloc[1] == MOTIVO_NAO_ENCONTRADO
    assert df["motivo_falha"].take([0, 2]).isna().all()
    assert pedidos == [1, 2, 3]


def test_lote_passa_o_sinal_do_nao_encontrado_ao_aviso():
    lote = dataclasses.replace(LOTE, sinal_nao_encontrado="a fonte diz 404")

    with pytest.warns(UserWarning, match=r"2: nao_encontrado\. nao_encontrado: a fonte diz 404\. As linhas"):
        baixar_em_lote(pd.DataFrame({"codigo": [1, 2]}), _baixar({2: _ErroDeOutraArea("x")}, []), lote, CHAMADA)


@pytest.mark.parametrize(
    "erro", [OSError("Could not find a suitable TLS CA certificate bundle"), ValueError("x"), KeyError("x")]
)
def test_erro_que_nao_e_de_gravacao_vira_linha_e_o_lote_segue(erro):
    """O ``OSError`` que não é de disco e o erro de parse viram ``resposta_inesperada``, pela matriz de falhas."""
    # O ``requests`` levanta ``OSError`` puro para o arquivo de certificados que não existe.
    pedidos: list[int] = []
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = baixar_em_lote(pd.DataFrame({"codigo": [1, 2]}), _baixar({1: erro}, pedidos), LOTE, CHAMADA)
    assert df["motivo_falha"].iloc[0] == "resposta_inesperada"
    assert pd.isna(df["motivo_falha"].iloc[1])
    assert pedidos == [1, 2]


def test_gravar_arquivo_levanta_erro_de_gravacao_com_o_errno_original(tmp_path):
    destino = tmp_path / "a.pdf"
    destino.mkdir()

    with pytest.raises(ErroDeGravacaoError) as info:
        gravar_arquivo(b"%PDF", destino)

    # O Windows responde PermissionError a quem grava sobre uma pasta.
    assert isinstance(info.value.__cause__, PermissionError if sys.platform == "win32" else IsADirectoryError)
    assert str(info.value) == str(info.value.__cause__)
    assert info.value.errno == info.value.__cause__.errno
    assert not (tmp_path / "a.tmp").exists()


def test_gravar_arquivo_cria_as_pastas_que_faltam(tmp_path):
    destino = tmp_path / "processo" / "pecas" / "a.pdf"

    assert gravar_arquivo(b"%PDF", destino) == destino
    assert destino.read_bytes() == b"%PDF"
    assert not destino.with_suffix(".tmp").exists()


def test_tabela_sem_linhas_e_sem_colunas_sai_com_as_duas_colunas_sem_pedido(recwarn):
    # O cjsg/cjpg sem resultado devolve ``pd.DataFrame()``, de forma (0, 0).
    pedidos: list[int] = []

    df = baixar_em_lote(pd.DataFrame(), _baixar({}, pedidos), LOTE, CHAMADA)

    assert df.empty
    assert list(df.columns) == ["caminho", "motivo_falha"]
    assert pedidos == []
    assert not recwarn.list


@pytest.mark.parametrize("com_pasta", [False, True])
def test_tabela_sem_linhas_sai_com_as_duas_colunas_de_texto(tmp_path, com_pasta):
    inp = RetomadaMixin(retomada=tmp_path) if com_pasta else None

    df = baixar_em_lote(pd.DataFrame({"codigo": []}), _baixar({}, []), LOTE, CHAMADA, inp=inp)

    assert df.empty
    assert [df[coluna].dtype for coluna in ("caminho", "motivo_falha")] == [object, object]


def test_tabela_vazia_com_colunas_mas_sem_a_exigida_continua_levantando():
    with pytest.raises(ValueError, match=r"tabela sem as colunas \['codigo'\]"):
        baixar_em_lote(pd.DataFrame(columns=["outra"]), _baixar({}, []), LOTE, CHAMADA)


@pytest.mark.parametrize(
    ("valores", "esperado"),
    [
        ({"processo": "0001", "codigo": 7}, "0001"),
        ({"processo": float("nan"), "codigo": 123.0}, "123"),
        ({"processo": None, "codigo": "abc"}, "abc"),
        ({"processo": "  ", "codigo": pd.NA}, "(sem processo nem codigo)"),
        ({"processo": pd.NaT, "codigo": None}, "(sem processo nem codigo)"),
        ({"processo": 1.5, "codigo": None}, "1.5"),
        # O ``bool`` não é rótulo: passa à coluna seguinte, como no código do eSAJ e do TSE.
        ({"processo": True, "codigo": " 7 "}, "7"),
    ],
)
def test_rotulo_da_linha_pula_a_celula_vazia(valores, esperado):
    (linha,) = pd.DataFrame([valores]).astype(object).itertuples(index=False)

    assert rotulo_da_linha(linha, "processo", "codigo") == esperado


def test_rotulo_da_linha_sem_a_coluna():
    (linha,) = pd.DataFrame({"outra": [1]}).itertuples(index=False)

    assert rotulo_da_linha(linha, "processo") == "(sem processo)"


def _impressao(processos, codigos, dtype=None):
    return impressao_das_linhas(
        pd.DataFrame({"processo": processos, "codigo": pd.Series(codigos, dtype=dtype), "outra": range(len(codigos))}),
        ("processo", "codigo"),
    )


@pytest.mark.parametrize(
    ("codigos", "dtype"),
    [
        # O código do cjsg (texto ou int) e o da mesma tabela lida de CSV ou parquet com célula vazia (float).
        ([3834193.0, 12.0], "float64"),
        ([3834193, 12], "int64"),
        ([3834193, 12], "Int64"),
        (["3834193", " 12 "], object),
        ([3834193.0, 12.0], "float32"),
    ],
)
def test_impressao_das_linhas_le_cada_celula_como_o_codigo(codigos, dtype):
    assert _impressao(["a", "b"], codigos, dtype) == _impressao(["a", "b"], ["3834193", "12"])


@pytest.mark.parametrize("vazia", [None, float("nan"), pd.NA, pd.NaT, "", "  "])
def test_impressao_das_linhas_le_toda_celula_vazia_igual(vazia):
    assert _impressao(["a", vazia], ["1", vazia], object) == _impressao(["a", None], ["1", None], object)


def test_impressao_das_linhas_separa_outra_tabela():
    original = _impressao(["a", "b"], ["1", "2"])

    assert _impressao(["b", "a"], ["2", "1"]) != original
    assert _impressao(["a", "b"], ["1", "3"]) != original
    assert _impressao(["a", "b"], [1.5, 2.0]) != original
    # O ``bool`` não é código: não se confunde com a célula vazia.
    assert _impressao(["a", "b"], [True, None], object) != _impressao(["a", "b"], [None, None], object)
