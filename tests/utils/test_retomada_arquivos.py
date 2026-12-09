"""A conferência dos arquivos da pasta de ``retomada=``: o tamanho e o sha256 de cada tabela, gravados no índice.

O arquivo danificado no disco recusa a pasta ao abri-la, antes de qualquer
requisição e sem apagar nada (``utils/pagination/_indice.py``).
"""
from __future__ import annotations

import hashlib
import json

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.utils.pagination.retomada import INDICE, abrir_retomada
from tests.utils.test_retomada import _baixar, _Entrada, _pagina, _parse, _Portal


def _linhas(pasta) -> list[dict]:
    return [json.loads(linha) for linha in (pasta / INDICE).read_text(encoding="utf-8").splitlines()]


def _interrompida(pasta) -> None:
    """Uma coleta que parou na página 3: as páginas 1 e 2 ficam na pasta."""
    with pytest.raises(ColetaParcialError):
        _baixar(pasta, _Portal(falhar=(3,)))


def _truncar(caminho) -> None:
    caminho.write_bytes(caminho.read_bytes()[:-10])


def _trocar_um_byte(caminho) -> None:
    """Mesmo tamanho, outro conteúdo: só o sha256 acusa."""
    conteudo = bytearray(caminho.read_bytes())
    conteudo[len(conteudo) // 2] ^= 0xFF
    caminho.write_bytes(bytes(conteudo))


def _abrir(inp: _Entrada):
    return abrir_retomada(inp, tribunal="TESTE", metodo="cjsg")


def _tabela(*ids: str) -> pd.DataFrame:
    return pd.DataFrame({"id": list(ids)})


def test_linha_da_unidade_grava_o_tamanho_e_o_sha256_do_arquivo(tmp_path):
    _baixar(tmp_path, _Portal())

    unidades = [linha for linha in _linhas(tmp_path) if "arquivo" in linha]
    assert len(unidades) == 3
    for linha in unidades:
        conteudo = (tmp_path / linha["arquivo"]).read_bytes()
        assert linha["tamanho"] == len(conteudo)
        assert linha["sha256"] == hashlib.sha256(conteudo).hexdigest()


@pytest.mark.parametrize(
    ("danificar", "defeito"),
    [
        (_truncar, r"tem \d+ bytes, e foi gravado com \d+"),
        (_trocar_um_byte, "o conteúdo não confere com o sha256 gravado"),
    ],
)
def test_arquivo_danificado_recusa_a_pasta_antes_de_requisitar_sem_apagar(tmp_path, danificar, defeito):
    _interrompida(tmp_path)
    arquivo = next(linha["arquivo"] for linha in _linhas(tmp_path) if linha.get("pagina") == 2)
    danificar(tmp_path / arquivo)
    conteudo = (tmp_path / arquivo).read_bytes()
    portal = _Portal()

    with pytest.raises(PastaRecusadaError, match=rf"{arquivo} \({defeito}\).*Apague esses arquivos") as erro:
        _baixar(tmp_path, portal)

    assert isinstance(erro.value, ValueError)
    assert portal.pedidas == []
    assert (tmp_path / arquivo).read_bytes() == conteudo  # nada apagado nem regravado


def test_arquivo_danificado_apagado_e_pedido_de_novo(tmp_path):
    """A saída que a mensagem dá: o arquivo apagado faz a retomada pedir só a unidade dele."""
    _interrompida(tmp_path)
    arquivo = next(linha["arquivo"] for linha in _linhas(tmp_path) if linha.get("pagina") == 2)
    _truncar(tmp_path / arquivo)
    with pytest.raises(PastaRecusadaError):
        _baixar(tmp_path, _Portal())
    (tmp_path / arquivo).unlink()
    portal = _Portal()

    df = _baixar(tmp_path, portal)

    assert portal.pedidas == [1, 2, 3]  # a 1 para ler o total; a 2, a do arquivo apagado; a 3, a que faltava
    pd.testing.assert_frame_equal(df, _parse([_pagina(n) for n in (1, 2, 3)]))


def test_arquivo_danificado_de_parte_concluida_manda_restaurar_ou_usar_outra_pasta(tmp_path):
    """Na parte concluída, a unidade do arquivo apagado não voltaria a ser pedida: a mensagem não manda apagar."""
    inp = _Entrada(retomada=tmp_path)
    with _abrir(inp) as retomada:
        assert retomada is not None
        janela = retomada.parte("2024-01-01_2024-01-31")
        janela.gravar(1, _tabela("a"), (1, ["a"]))
        janela.concluir()
    _trocar_um_byte(next((tmp_path / "partes").rglob("*.parquet")))

    restaure = "Restaure esses arquivos de uma cópia, ou use outra pasta"
    with pytest.raises(PastaRecusadaError, match=restaure) as erro, _abrir(inp):
        pass
    assert "Apague" not in str(erro.value)


def test_so_as_unidades_que_valem_sao_conferidas(tmp_path):
    """O arquivo da tentativa descartada pode mudar: a pasta não é recusada por ele."""
    inp = _Entrada(retomada=tmp_path)
    with _abrir(inp) as retomada:
        assert retomada is not None
        janela = retomada.parte("2024-01-01_2024-01-31")
        janela.gravar(1, _tabela("a"), (1, ["a"]))
        janela.descartar()
    _trocar_um_byte(next((tmp_path / "partes").rglob("*.parquet")))

    with _abrir(inp) as retomada:
        assert retomada is not None
        assert retomada.parte("2024-01-01_2024-01-31").gravadas() == {}


def test_unidade_gravada_de_novo_com_queda_antes_da_linha_e_pedida_de_novo(tmp_path):
    """O item pedido de novo grava por cima do arquivo dele; sem a linha nova, a pasta não é recusada pela antiga."""
    inp = _Entrada(retomada=tmp_path)
    with _abrir(inp) as retomada:
        assert retomada is not None
        retomada.gravar(1, _tabela("falhou"), (1, ["falhou"]), motivo="erro_http")
        retomada.gravar(1, _tabela("veio", "inteiro"), (2, ["veio", "inteiro"]))
    # A queda entre o arquivo novo e a linha dele: o arquivo fica, a linha não.
    indice = tmp_path / INDICE
    linhas = indice.read_text(encoding="utf-8").splitlines()
    assert json.loads(linhas[-1])["chaves"] == ["veio", "inteiro"]
    indice.write_text("".join(f"{linha}\n" for linha in linhas[:-1]), encoding="utf-8")

    with _abrir(inp) as retomada:
        assert retomada is not None
        assert retomada.gravadas() == {}  # nem a antiga, que o arquivo novo cobriu, nem a nova, sem linha


def test_unidade_gravada_de_novo_vale_pela_ultima_gravacao(tmp_path):
    inp = _Entrada(retomada=tmp_path)
    with _abrir(inp) as retomada:
        assert retomada is not None
        retomada.gravar(1, _tabela("falhou"), (1, ["falhou"]), motivo="erro_http")
        retomada.gravar(1, _tabela("veio"), (1, ["veio"]))

    with _abrir(inp) as retomada:
        assert retomada is not None
        assert retomada.gravadas()[1].chaves == ("veio",)
        assert retomada.gravadas()[1].motivo is None


def test_pasta_recusada_com_linha_cortada_no_indice_fica_como_estava(tmp_path):
    """Ler o índice não grava: a quebra que separa a linha cortada só vai com a próxima linha, da pasta aceita."""
    _interrompida(tmp_path)
    indice = tmp_path / INDICE
    indice.write_bytes(indice.read_bytes() + b'{"pagina": 3, "jan')  # a queda no meio da gravação de uma linha
    antes = indice.read_bytes()

    with pytest.raises(PastaRecusadaError, match="outra busca"):
        _baixar(tmp_path, _Portal(), pesquisa="outra")

    assert indice.read_bytes() == antes
