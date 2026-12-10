"""Contratos do laço comum dos downloads em lote (``juscraper.core.lote``)."""
import dataclasses
import logging
import re
from collections import namedtuple

import numpy as np
import pandas as pd
import pytest

from juscraper.core.download import ErroDeGravacaoError, gravar_arquivo
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, ErroComMotivo
from juscraper.core.lote import DownloadEmLote, baixar_em_lote, celula_vazia, rotulo_da_linha, texto_da_celula
from juscraper.courts._esaj.acordao import EntradaInvalidaError, codigo_da_linha
from juscraper.courts.tse.download import CodigoInvalidoError, normalizar_codigo_decisao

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


def test_excecao_com_motivo_vira_linha_com_o_motivo_da_classe_e_o_lote_segue():
    """Sem lista por lote: toda ``ErroComMotivo`` vira linha com o ``motivo`` da classe.

    Vale para todo lote, porque a captura é a constante ``_FALHAS_DA_LINHA`` e
    nenhum campo de ``DownloadEmLote`` a muda.
    """
    pedidos: list[int] = []

    with pytest.warns(UserWarning, match=r"1 download\(s\) falharam.*2: nao_encontrado"):
        df = baixar_em_lote(
            pd.DataFrame({"codigo": [1, 2, 3]}), _baixar({2: _ErroDeOutraArea("x")}, pedidos), LOTE, "Raspador.baixar"
        )

    assert df["motivo_falha"].iloc[1] == MOTIVO_NAO_ENCONTRADO
    assert df["motivo_falha"].take([0, 2]).isna().all()
    assert pedidos == [1, 2, 3]


def test_lote_passa_o_sinal_do_nao_encontrado_ao_aviso():
    lote = dataclasses.replace(LOTE, sinal_nao_encontrado="a fonte diz 404")

    with pytest.warns(UserWarning, match=r"2: nao_encontrado\. nao_encontrado: a fonte diz 404\. As linhas"):
        baixar_em_lote(pd.DataFrame({"codigo": [1, 2]}), _baixar({2: _ErroDeOutraArea("x")}, []), lote, "R.baixar")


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


# (valor, vazia, texto): a célula da tabela de entrada como o pandas a entrega.
CELULAS = [
    (None, True, ""),
    (float("nan"), True, ""),
    (np.nan, True, ""),
    (np.float32("nan"), True, ""),
    (pd.NA, True, ""),
    (pd.NaT, True, ""),
    ("", True, ""),
    ("  ", True, ""),
    (" 123 ", False, "123"),
    (np.float32(3834193.0), False, "3834193"),
    (np.float64(3834193.0), False, "3834193"),
    (3834193.0, False, "3834193"),
    (np.int64(3834193), False, "3834193"),
    (3834193, False, "3834193"),
    (1.5, False, "1.5"),
    (np.float32(1.5), False, "1.5"),
    # O ``float32`` só guarda inteiros exatos até 2 ** 24: acima, o valor pode ser o vizinho do código
    # (20401627 vira 20401628) e fica com o texto do ``float``, que nenhum código aceita.
    (np.float32(16777215), False, "16777215"),
    (np.float32(20401627), False, "2.0401628e+07"),
    (float(2**53 - 1), False, "9007199254740991"),
    (float(2**53), False, "9007199254740992.0"),
    (-7, False, "-7"),
    (True, False, None),
    (False, False, None),
    (np.True_, False, None),
    (["1"], False, "['1']"),
]


@pytest.mark.parametrize(("valor", "vazia", "texto"), CELULAS)
def test_celula_da_tabela_de_entrada(valor, vazia, texto):
    assert celula_vazia(valor) is vazia
    assert texto_da_celula(valor) == texto


def _codigo_ou_none(ler):
    try:
        return ler()
    except (EntradaInvalidaError, CodigoInvalidoError):
        return None


@pytest.mark.parametrize(("valor", "texto"), [(valor, texto) for valor, _, texto in CELULAS])
def test_rotulo_e_codigos_do_esaj_e_do_tse_leem_a_celula_do_mesmo_jeito(valor, texto):
    """A mesma célula dá o mesmo texto no rótulo do lote, no código do eSAJ e no do TSE."""
    linha = namedtuple("Linha", ["codigo"])(valor)
    esaj = _codigo_ou_none(lambda: codigo_da_linha("codigo", valor, re.compile(r"\d+"), "cjsg"))
    tse = _codigo_ou_none(lambda: normalizar_codigo_decisao(valor))

    assert rotulo_da_linha(linha, "codigo") == (texto or "(sem codigo)")
    assert esaj == tse == (texto if texto and texto.isdigit() else None)
