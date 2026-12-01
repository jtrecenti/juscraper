"""Contratos do laço comum dos downloads em lote (``juscraper.core.lote``)."""
import logging

import pandas as pd
import pytest

from juscraper.core.download import ErroDeGravacaoError, gravar_arquivo
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, ErroComMotivo
from juscraper.core.lote import DownloadEmLote, baixar_em_lote
from tests.schemas._registro import modulos

LOTE = DownloadEmLote(
    origem="tabela",
    colunas=("codigo",),
    coluna_caminho="caminho",
    descricao="download(s)",
    logger=logging.getLogger("juscraper.teste"),
    rotulo=lambda linha: str(linha.codigo),
)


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
        (BotChallengeBlockedError("TJSP", "https://esaj.tjsp.jus.br/cposg/show.do"), "bloqueio_anti_bot"),
    ],
)
def test_falha_que_se_repete_vira_linha_e_encerra_o_lote(erro, motivo):
    pedidos: list[int] = []
    tabela = pd.DataFrame({"codigo": [1, 2, 3]})

    with pytest.warns(UserWarning, match=rf"2 download\(s\) falharam.*2: {motivo}"):
        df = baixar_em_lote(tabela, _baixar({2: erro}, pedidos), LOTE, "Raspador.baixar")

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
        df = baixar_em_lote(pd.DataFrame({"codigo": [1, 2, 3]}), _baixar({2: erro}, pedidos), LOTE, "Raspador.baixar")

    assert df["caminho"].isna().tolist() == [False, True, False]
    assert df["caminho"].iloc[2] == "/pasta/3.pdf"
    assert df["motivo_falha"].iloc[1] == "resposta_inesperada"
    assert df["motivo_falha"].take([0, 2]).isna().all()
    assert pedidos == [1, 2, 3]


class _ErroDeOutraArea(ErroComMotivo):
    """Exceção com motivo que nenhum lote nomeia."""

    motivo = MOTIVO_NAO_ENCONTRADO


def _lotes_do_pacote() -> list[DownloadEmLote]:
    """Todo ``DownloadEmLote`` de módulo do pacote."""
    return [valor for modulo in modulos() for valor in vars(modulo).values() if isinstance(valor, DownloadEmLote)]


def test_descoberta_acha_os_lotes_do_pacote():
    # A descoberta acha os 4 lotes de hoje; um lote novo entra no teste abaixo sem ninguém lembrar dele.
    assert {lote.logger.name for lote in _lotes_do_pacote()} >= {
        "juscraper._esaj.acordao", "juscraper._esaj.acordao_cjsg", "juscraper._esaj.sentenca", "juscraper.tse",
    }


@pytest.mark.parametrize("lote", [*_lotes_do_pacote(), LOTE], ids=lambda lote: lote.logger.name)
def test_excecao_com_motivo_vira_linha_com_o_motivo_da_classe_em_todo_lote(lote):
    """Sem lista por lote: toda ``ErroComMotivo`` vira linha com o ``motivo`` da classe, e o lote segue."""
    tabela = pd.DataFrame({coluna: ["1", "2"] for coluna in lote.colunas})

    def baixar(linha):
        if getattr(linha, lote.colunas[0]) == "1":
            raise _ErroDeOutraArea("sem o documento")
        return "/pasta/2.pdf"

    with pytest.warns(UserWarning, match="1 download"):
        df = baixar_em_lote(tabela, baixar, lote, "Raspador.baixar")

    assert pd.isna(df[lote.coluna_caminho].iloc[0])
    assert df[lote.coluna_caminho].iloc[1] == "/pasta/2.pdf"
    assert df["motivo_falha"].iloc[0] == MOTIVO_NAO_ENCONTRADO
    assert pd.isna(df["motivo_falha"].iloc[1])


@pytest.mark.parametrize("erro", [OSError("Could not find a suitable TLS CA certificate bundle"), ValueError("x")])
def test_erro_que_nao_e_de_gravacao_continua_propagando(erro):
    # O ``requests`` levanta ``OSError`` puro para o arquivo de certificados que não existe.
    with pytest.raises(type(erro)):
        baixar_em_lote(pd.DataFrame({"codigo": [1, 2]}), _baixar({1: erro}, []), LOTE, "Raspador.baixar")


def test_gravar_arquivo_levanta_erro_de_gravacao_com_o_errno_original(tmp_path):
    destino = tmp_path / "a.pdf"
    destino.mkdir()

    with pytest.raises(ErroDeGravacaoError) as info:
        gravar_arquivo(b"%PDF", destino)

    assert isinstance(info.value.__cause__, IsADirectoryError)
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

    df = baixar_em_lote(pd.DataFrame(), _baixar({}, pedidos), LOTE, "Raspador.baixar")

    assert df.empty
    assert list(df.columns) == ["caminho", "motivo_falha"]
    assert pedidos == []
    assert not recwarn.list


def test_tabela_vazia_com_colunas_mas_sem_a_exigida_continua_levantando():
    with pytest.raises(ValueError, match=r"tabela sem as colunas \['codigo'\]"):
        baixar_em_lote(pd.DataFrame(columns=["outra"]), _baixar({}, []), LOTE, "Raspador.baixar")
