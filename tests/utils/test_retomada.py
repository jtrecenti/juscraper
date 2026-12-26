"""A pasta de ``retomada=`` e o laço comum com ela (``utils/pagination/retomada.py``).

As páginas são dicionários de mentira: ``{"pagina": n, "itens": [...]}``, e o
parse vira cada item numa linha. Os contratos por tribunal ficam em
``tests/<sigla>/test_cjsg_retomada_contract.py``.
"""
from __future__ import annotations

import contextlib
import json
import os
import pickle
import sqlite3
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path, PureWindowsPath
from typing import Any

import pandas as pd
import pytest

from juscraper.common import identidade as _identidade
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError, PastaRecusadaError
from juscraper.schemas import PaginasMixin, RetomadaMixin
from juscraper.utils.pagination import (
    PastaDeRetomada,
    Retomada,
    _tabelas,
    baixar_com_retomada,
    baixar_paginas_pedidas,
    identidade_da_busca,
    identificar_selecao,
    selecao_de_paginas,
    tabela_da_retomada,
)
from juscraper.utils.pagination.chaves import LIMITE_DA_CHAVE, chave_canonica, chaves_das_listas
from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.pagination.pasta import BANCO, FORMATO, travar_pasta
from juscraper.utils.pagination.retomada import abrir_retomada
from juscraper.utils.params import apply_input_pipeline_search
from tests._helpers import gravar_meta_da_retomada, meta_da_retomada
from tests.utils._retomada import POR_PAGINA, _contagem, _Entrada, _pagina, _parse, _Portal


def _da_pasta(pasta: PastaDeRetomada, ler: Callable[[list], pd.DataFrame]) -> pd.DataFrame:
    """A tabela da pasta da busca de teste (``TESTE.cjsg``), como o ``*_parse`` de um raspador a lê."""
    return tabela_da_retomada(pasta, ler, tribunal="TESTE", metodo="cjsg")


def _itens(pagina: dict) -> tuple[int, list[str]]:
    return len(pagina["itens"]), pagina["itens"]


def _baixar(
    pasta, portal: _Portal, paginas=None, refazer: Callable[[Retomada, int], bool] | None = None, **extra
) -> pd.DataFrame:
    """Baixa como o ``cjsg_download`` + ``cjsg_parse`` de um raspador: abre a pasta, roda o laço e lê a pasta."""
    inp = _Entrada(paginas=paginas, retomada=pasta, **extra)
    caminho = baixar_com_retomada(
        inp,
        tribunal="TESTE",
        metodo="cjsg",
        baixar=lambda retomada: baixar_paginas_pedidas(
            inp.paginas_normalizadas, portal, _contagem, OpcoesDoLaco(
                tribunal="TESTE",
                ler_parcial=_parse,
                sleep_time=0,
                itens_da_pagina=_itens,
                retomada=retomada,
                refazer=refazer,
            ),
        ),
    )
    assert caminho == str(pasta)
    return _da_pasta(caminho, _parse)


def test_coleta_com_retomada_da_o_mesmo_resultado(tmp_path):
    portal = _Portal()
    df = _baixar(tmp_path / "coleta", portal)

    esperado = _parse([_pagina(n) for n in (1, 2, 3)])
    pd.testing.assert_frame_equal(df, esperado)
    assert portal.pedidas == [1, 2, 3]
    assert repr(df.loc[1, "data"]) == "NaT"  # a data ausente volta NaT, como no parse, e não None


def test_interrupcao_e_retomada_sem_repetir_pagina(tmp_path):
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))
    assert list(erro.value.resultado["id"]) == ["doc0", "doc1", "doc2", "doc3"]
    assert "mesma retomada=" in str(erro.value)

    portal = _Portal()
    df = _baixar(tmp_path, portal)

    assert portal.pedidas == [1, 3]  # a página 1 de novo, só para ler o total de agora
    pd.testing.assert_frame_equal(df, _parse([_pagina(n) for n in (1, 2, 3)]))


def test_nota_da_falha_entra_na_mensagem(tmp_path):
    """A nota do erro da página sai na mensagem, que o ``{exc!r}`` não mostrava."""
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,), nota="Antes do 401, 2 download(s) falharam."))
    assert "a coleta parou (ConnectionError('página 3') Antes do 401, 2 download(s) falharam)" in str(erro.value)


def test_falha_da_primeira_requisicao_com_paginas_de_outra_sessao_e_coleta_parcial(tmp_path):
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))

    assert len(erro.value.resultado) == 4


def test_falha_sem_pagina_gravada_relanca_com_nota_da_pasta(tmp_path):
    with pytest.raises(ConnectionError) as erro:
        _baixar(tmp_path, _Portal(falhar=(1,)))
    assert any("mesma retomada=" in nota for nota in erro.value.__notes__)


def test_coleta_completa_nao_requisita(tmp_path):
    _baixar(tmp_path, _Portal())
    portal = _Portal()

    _baixar(tmp_path, portal)

    assert portal.pedidas == []


def test_refazer_pede_de_novo_so_a_pagina_marcada(tmp_path):
    completa = _baixar(tmp_path, _Portal())
    portal = _Portal()

    refeita = _baixar(tmp_path, portal, refazer=lambda _retomada, pagina: pagina == 2)

    assert portal.pedidas == [1, 2]  # a página 1 de novo, só para ler o total de agora
    pd.testing.assert_frame_equal(refeita, completa)


def test_refazer_que_falha_deixa_a_pagina_gravada(tmp_path):
    """A página marcada só sai da pasta quando a nova é gravada: a falha no pedido não a tira do resultado parcial."""
    completa = _baixar(tmp_path, _Portal())

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(2,)), refazer=lambda _retomada, pagina: pagina == 2)

    pd.testing.assert_frame_equal(erro.value.resultado, completa)


def test_parametros_diferentes_levantam_antes_de_requisitar(tmp_path):
    _baixar(tmp_path, _Portal(), paginas=[1, 2])
    portal = _Portal()

    with pytest.raises(ValueError, match="paginas"):
        _baixar(tmp_path, portal, paginas=[1, 2, 3])
    with pytest.raises(ValueError, match="pesquisa"):
        _baixar(tmp_path, portal, paginas=[1, 2], pesquisa="outra")
    assert portal.pedidas == []


def test_selecao_equivalente_e_a_mesma_busca(tmp_path):
    _baixar(tmp_path, _Portal(), paginas=2)
    portal = _Portal()

    _baixar(tmp_path, portal, paginas=range(1, 3))

    assert portal.pedidas == []


def test_ordem_pedida_e_preservada(tmp_path):
    df = _baixar(tmp_path, _Portal(), paginas=[3, 1])

    assert list(df["pagina"].drop_duplicates()) == [3, 1]


def test_total_que_muda_recomeca_com_aviso(tmp_path):
    """Com outro total, as páginas gravadas são descartadas e a busca é baixada de novo: a coleta é a de agora."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))
    portal = _Portal(total=7)

    with pytest.warns(UserWarning, match=r"mudou de 5 para 7 .*As 2 página\(s\) gravadas .*saem do resultado"):
        df = _baixar(tmp_path, portal)

    assert portal.pedidas == [1, 2, 3, 4]  # a 1 conta e é gravada de novo, e a 2 volta
    pd.testing.assert_frame_equal(df, _parse([_pagina(n, 7) for n in (1, 2, 3, 4)]))
    portal = _Portal(total=7)
    pd.testing.assert_frame_equal(_baixar(tmp_path, portal), df)
    assert portal.pedidas == []  # completa pelos totais novos


def test_total_que_muda_com_a_pagina_que_repete_uma_gravada_nao_prende_a_retomada(tmp_path):
    """O item que saiu do portal desloca os seguintes: a página nova repetiria uma gravada, e toda sessão levantaria."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(total=7, falhar=(3,)))  # gravadas 1 (doc0, doc1) e 2 (doc2, doc3)

    class _SemODoc0(_Portal):
        def __call__(self, pagina: int) -> dict:
            self.pedidas.append(pagina)
            itens = [f"doc{i}" for i in range(1, 7)][(pagina - 1) * POR_PAGINA:pagina * POR_PAGINA]
            return {"pagina": pagina, "total": 6, "itens": itens}

    with pytest.warns(UserWarning, match="mudou de 7 para 6"):
        df = _baixar(tmp_path, _SemODoc0())

    assert df["id"].tolist() == [f"doc{i}" for i in range(1, 7)]


def test_parte_completa_com_a_pagina_1_avisa_do_total_novo_e_fica_como_estava(tmp_path):
    """O portal que abre a busca na página 1 lê o total também com a pasta completa; com outro, ela não recomeça.

    Como a janela completa da divisão: a coleta completa fica como a sessão que a concluiu, sem as páginas do
    total novo, que se misturariam às gravadas, e o total gravado fica, para a sessão seguinte avisar de novo.
    """
    def baixar(portal: _Portal) -> pd.DataFrame:
        inp = _Entrada(retomada=tmp_path)
        with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
            baixar_paginas_pedidas(None, portal, _contagem, OpcoesDoLaco(
                tribunal="TESTE",
                ler_parcial=_parse,
                sleep_time=0,
                pagina_1=portal(1),
                itens_da_pagina=_itens,
                retomada=retomada,
            ))
        return _da_pasta(tmp_path, _parse)

    completa = baixar(_Portal())
    portal = _Portal(total=7)
    for _ in range(2):
        with pytest.warns(UserWarning, match=r"mudou de 5 para 7 .*está completa e fica como"):
            df = baixar(portal)
        pd.testing.assert_frame_equal(df, completa)
    assert portal.pedidas == [1, 1]  # só a página 1 de cada sessão, a que abre a busca


def test_queda_entre_o_descarte_e_os_totais_novos_recomeca_de_novo(tmp_path):
    """A linha que descarta vai antes dos totais novos: a queda entre os dois faz a sessão seguinte recomeçar."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.descartar()  # a sessão caiu logo depois do descarte, antes de gravar os totais novos
    portal = _Portal(total=7)

    df = _baixar(tmp_path, portal)  # sem página gravada, nada a descartar nem a avisar

    assert portal.pedidas == [1, 2, 3, 4]
    assert len(df) == 7


def test_pagina_nova_que_repete_uma_gravada_levanta(tmp_path):
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))

    class _Repete(_Portal):
        def __call__(self, pagina: int) -> dict:
            return {**_pagina(2), "pagina": pagina}

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Repete())
    assert isinstance(erro.value.__cause__, PaginaInesperadaError)


def test_banco_corrompido_e_recusado_ao_abrir(tmp_path):
    (tmp_path / BANCO).write_bytes(b"nao e um banco sqlite valido")
    with pytest.raises(PastaRecusadaError, match="corrompido"):
        _baixar(tmp_path, _Portal())


@pytest.mark.parametrize(
    ("primeira", "segunda"),
    [
        ("pdfs/", Path("pdfs")),
        (Path("pdfs"), "pdfs/"),
        ("./pdfs", "pdfs"),
        ("pdfs", Path("./pdfs/")),
        ("a//b/./c/", "a/b/c"),
    ],
)
def test_caminho_escrito_de_outro_jeito_e_a_mesma_busca(tmp_path, primeira, segunda):
    pasta = tmp_path / "coleta"
    _baixar(pasta, _Portal(), diretorio=primeira)
    portal = _Portal()

    _baixar(pasta, portal, diretorio=segunda)

    assert portal.pedidas == []
    assert meta_da_retomada(pasta, "identidade")["busca"]["diretorio"] == Path(segunda).as_posix()


def test_caminho_relativo_e_absoluto_sao_buscas_diferentes(tmp_path):
    """O caminho não é resolvido: ``pdfs`` e ``/abs/pdfs`` são buscas diferentes."""
    pasta = tmp_path / "coleta"
    _baixar(pasta, _Portal(), diretorio="pdfs")
    portal = _Portal()

    with pytest.raises(PastaRecusadaError, match="diretorio"):
        _baixar(pasta, portal, diretorio=tmp_path / "pdfs")
    assert portal.pedidas == []


def test_diretorio_vazio_nao_e_a_pasta_atual(tmp_path):
    """``diretorio=""`` é lido como ausente (``download_path``), e ``"."`` é a pasta atual: buscas diferentes."""
    pasta = tmp_path / "coleta"
    _baixar(pasta, _Portal(), diretorio="")

    with pytest.raises(PastaRecusadaError, match="diretorio"):
        _baixar(pasta, _Portal(), diretorio=".")


def test_caminho_do_windows_entra_com_barra_normal(monkeypatch):
    """A identidade não depende do sistema: no Windows, a barra invertida entra como ``/``, a do Linux."""
    monkeypatch.setattr(_identidade, "PurePath", PureWindowsPath)

    def normalizada(busca: dict[str, Any]) -> Any:
        return _identidade.normalizar_caminhos({"busca": busca}, {"diretorio"})["busca"]

    assert normalizada({"diretorio": "dados\\pdfs\\", "pesquisa": "a\\b"}) == {
        "diretorio": "dados/pdfs", "pesquisa": "a\\b",
    }
    assert normalizada({"diretorio": "dados/pdfs/"}) == {"diretorio": "dados/pdfs"}


def test_identidade_normaliza_so_o_campo_de_caminho():
    """O texto de outro campo (``pesquisa``) entra como veio: só o campo de caminho é normalizado."""
    busca = identidade_da_busca(
        _Entrada(pesquisa="dano/", diretorio="./pdfs/"), tribunal="TESTE", metodo="cjsg"
    )["busca"]

    assert (busca["pesquisa"], busca["diretorio"]) == ("dano/", "pdfs")


def test_pasta_com_outros_arquivos_levanta(tmp_path):
    (tmp_path / "outro.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="não é de uma retomada"):
        _baixar(tmp_path, _Portal())
    assert [p.name for p in tmp_path.iterdir()] == ["outro.txt"]  # nem a trava fica


def test_diferenca_da_busca_mostra_so_os_valores_que_servem_na_chamada():
    """O número e a opção saem com os dois valores; a data, a frase, a lista, o sha256 e o campo novo, só o nome."""
    gravada = {"base": "decisoes", "tamanho": 10, "data": "01012020", "pesquisa": "dano moral", "ids": "a" * 64}
    atual = {"base": "acordaos", "tamanho": 50, "data": "01012021", "pesquisa": "dano", "ids": "b" * 64, "novo": 1}

    assert _identidade.diferencas_da_busca({"busca": gravada}, {"busca": atual}) == (
        "parâmetros que diferem: base ('decisoes' na pasta, 'acordaos' agora), data, ids, novo, pesquisa, "
        "tamanho (10 na pasta, 50 agora)"
    )


def test_pasta_em_uso_levanta(tmp_path):
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg"), pytest.raises(ValueError, match="em uso"):
        Retomada(tmp_path, identidade_da_busca(inp, tribunal="TESTE", metodo="cjsg"))


@pytest.mark.usefixtures("copia_da_trava")
def test_pasta_fechada_reabre_no_mesmo_processo_com_copia_da_trava_aberta(tmp_path):
    """Interrompida ou recusada, a pasta fechada reabre, mesmo com a cópia da trava que um filho de ``fork`` herda."""
    _baixar(tmp_path, _Portal(), paginas=[1])
    inp = _Entrada(paginas=[1], retomada=tmp_path)
    with pytest.raises(PastaRecusadaError, match="outra busca"):
        Retomada(tmp_path, identidade_da_busca(inp, tribunal="TESTE", metodo="cpopg"))
    with pytest.raises(KeyboardInterrupt), abrir_retomada(inp, tribunal="TESTE", metodo="cjsg"):
        raise KeyboardInterrupt

    _baixar(tmp_path, _Portal(), paginas=[1])


@pytest.mark.usefixtures("copia_da_trava")
def test_filho_de_fork_que_fecha_a_trava_nao_solta_a_do_pai(tmp_path, monkeypatch):
    """No filho de ``fork`` (outro processo), fechar a trava herdada só fecha a cópia dele; a do pai continua."""
    trava = travar_pasta(tmp_path)
    with monkeypatch.context() as filho:
        filho.setattr(os, "getpid", lambda: -1)
        trava.close()

    with pytest.raises(PastaRecusadaError, match="em uso"):
        travar_pasta(tmp_path)


def test_versao_diferente_avisa(tmp_path):
    _baixar(tmp_path, _Portal(), paginas=[1])
    gravar_meta_da_retomada(tmp_path, "juscraper", "0.0.1")

    with pytest.warns(UserWarning, match="0.0.1"):
        _baixar(tmp_path, _Portal(), paginas=[1])


def test_sem_retomada_nada_muda():
    inp = _Entrada()
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is None
    brutos = baixar_paginas_pedidas(
        None, _Portal(), _contagem,
            OpcoesDoLaco(tribunal="TESTE", ler_parcial=_parse, sleep_time=0, itens_da_pagina=_itens),
    )
    assert [p["pagina"] for p in brutos] == [1, 2, 3]


def test_pagina_1_aberta_antes_do_laco(tmp_path):
    """Com ``pagina_1`` (portal que abre a busca nela), a página 1 gravada não é regravada nem conferida de novo."""
    inp = _Entrada(retomada=tmp_path)
    for portal in (_Portal(falhar=(3,)), _Portal()):
        with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
            try:
                baixar_paginas_pedidas(
                    None, portal, _contagem, OpcoesDoLaco(
                        tribunal="TESTE",
                        ler_parcial=_parse,
                        sleep_time=0,
                        pagina_1=_pagina(1),
                        itens_da_pagina=_itens,
                        retomada=retomada,
                    ),
                )
            except ColetaParcialError:
                assert portal.pedidas == [2, 3]
    assert portal.pedidas == [3]  # com pagina_1, o total já veio nela
    assert len(_da_pasta(tmp_path, _parse)) == 5


def test_tabela_da_retomada_sem_pagina_le_a_busca_vazia(tmp_path):
    df = _baixar(tmp_path, _Portal(total=0))
    pd.testing.assert_frame_equal(df, _parse([]))


def test_tabela_da_retomada_de_pasta_que_nao_e_retomada(tmp_path):
    with pytest.raises(ValueError, match="não é uma pasta de retomada"):
        _da_pasta(tmp_path, _parse)


@pytest.mark.parametrize(("tribunal", "metodo"), [("OUTRO", "cjsg"), ("TESTE", "cjpg")])
def test_tabela_da_retomada_recusa_a_pasta_de_outra_coleta_sem_apagar(tmp_path, tribunal, metodo):
    """A pasta de outro tribunal ou método levanta ``PastaRecusadaError`` antes de ler, e fica como estava."""
    _baixar(tmp_path, _Portal())
    antes = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    recusa = rf"guarda a coleta de TESTE\.cjsg, e esta leitura é a de {tribunal}\.{metodo}"
    with pytest.raises(PastaRecusadaError, match=recusa):
        tabela_da_retomada(tmp_path, _parse, tribunal=tribunal, metodo=metodo)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == antes


def test_tabela_da_retomada_recusa_banco_ilegivel(tmp_path):
    (tmp_path / BANCO).write_bytes(b"corrompido")
    with pytest.raises(PastaRecusadaError, match="Banco de retomada corrompido"):
        _da_pasta(tmp_path, _parse)


def test_tabela_da_retomada_diz_que_outro_formato_e_outro_formato(tmp_path):
    """O banco de outro formato pode não ter ``identidade``: a recusa diz o formato, não "corrompido"."""
    with contextlib.closing(sqlite3.connect(tmp_path / BANCO)) as con, con:
        con.execute("CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
        con.execute("INSERT INTO meta (chave, valor) VALUES ('formato', ?)", (json.dumps(FORMATO + 1),))
    with pytest.raises(PastaRecusadaError, match="é de outro formato de retomada"):
        _da_pasta(tmp_path, _parse)


@pytest.mark.parametrize(
    ("paginas", "esperado"),
    [(None, None), (3, {"inicio": 1, "fim": 4, "passo": 1}), (range(1, 4), {"inicio": 1, "fim": 4, "passo": 1}),
     ([3, 1, 3], [3, 1])],
)
def test_identificar_selecao(paginas, esperado):
    assert identificar_selecao(selecao_de_paginas(paginas)) == esperado


def test_coluna_de_tipos_mistos_volta_com_o_tipo_de_cada_valor(tmp_path):
    """O portal que mistura número e texto numa coluna (TJDFT, ``codigoClasseCnj``) não quebra a gravação."""
    def _parse_misto(paginas: list[dict]) -> pd.DataFrame:
        linhas = [{"id": item, "classe": 198 if item.endswith(("0", "2", "4")) else "198", "nada": None}
                  for p in paginas for item in p["itens"]]
        return pd.DataFrame(linhas, columns=["id", "classe", "nada"])

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(
            None, _Portal(), _contagem, OpcoesDoLaco(
                tribunal="TESTE",
                ler_parcial=_parse_misto,
                sleep_time=0,
                itens_da_pagina=_itens,
                retomada=retomada,
            ),
        )

    df = _da_pasta(tmp_path, _parse_misto)

    pd.testing.assert_frame_equal(df, _parse_misto([_pagina(n) for n in (1, 2, 3)]))
    assert list(df["classe"]) == [198, "198", 198, "198", 198]


def test_pagina_de_tipos_mistos_e_pagina_de_texto_se_juntam_sem_trocar_tipos(tmp_path):
    """A página de tipos mistos e a seguinte, só de texto, juntam-se sem que o texto vire número."""
    def _parse_misto(paginas: list[dict]) -> pd.DataFrame:
        linhas = [{"id": item, "classe": 198 if item == "doc0" else "198"} for p in paginas for item in p["itens"]]
        return pd.DataFrame(linhas, columns=["id", "classe"])

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(
            None, _Portal(), _contagem, OpcoesDoLaco(
                tribunal="TESTE",
                ler_parcial=_parse_misto,
                sleep_time=0,
                itens_da_pagina=_itens,
                retomada=retomada,
            ),
        )

    assert list(_da_pasta(tmp_path, _parse_misto)["classe"]) == [198, "198", "198", "198", "198"]


class _EntradaComData(PaginasMixin, RetomadaMixin):
    pesquisa: str = "dano"
    data_julgamento_inicio: str | None = None
    data_julgamento_fim: str | None = None


def _entrada_no_dia(pasta, dia: date, mocker, **datas) -> _EntradaComData:
    """A entrada como o pipeline de parâmetros a monta no ``dia``, com o ``*_fim`` aberto preenchido."""

    class _Relogio(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ARG003 - assinatura de datetime.now
            return datetime(dia.year, dia.month, dia.day, 12, tzinfo=UTC)

    mocker.patch("juscraper.utils.params.datetime", _Relogio)
    with pytest.warns(UserWarning, match="não foi informada"):
        return apply_input_pipeline_search(
            _EntradaComData, "teste", pesquisa="dano", paginas=None, kwargs={"retomada": pasta}, **datas
        )


def test_fim_aberto_retoma_em_outro_dia_com_o_fim_da_primeira_sessao(tmp_path, mocker):
    """A busca só com início ganha ``*_fim`` = hoje; no dia seguinte, a retomada repete o fim da primeira sessão."""
    inp = _entrada_no_dia(tmp_path, date(2026, 12, 1), mocker, data_julgamento_inicio="01/01/2020")
    assert inp.data_julgamento_fim == "01/12/2026"
    with pytest.raises(ColetaParcialError), abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(None, _Portal(falhar=(3,)), _contagem, OpcoesDoLaco(
            tribunal="TESTE",
            ler_parcial=_parse,
            sleep_time=0,
            itens_da_pagina=_itens,
            retomada=retomada,
        ))

    inp = _entrada_no_dia(tmp_path, date(2026, 12, 2), mocker, data_julgamento_inicio="01/01/2020")
    assert inp.data_julgamento_fim == "01/12/2026"
    portal = _Portal()
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(None, portal, _contagem, OpcoesDoLaco(
            tribunal="TESTE",
            ler_parcial=_parse,
            sleep_time=0,
            itens_da_pagina=_itens,
            retomada=retomada,
        ))
    assert portal.pedidas == [1, 3]

    # O fim informado e diferente é outra busca.
    nova = _EntradaComData(retomada=tmp_path, data_julgamento_inicio="01/01/2020", data_julgamento_fim="02/12/2026")
    with pytest.raises(ValueError, match="data_julgamento_fim"), abrir_retomada(nova, tribunal="TESTE", metodo="cjsg"):
        pass


def test_pasta_sem_pagina_aceita_outra_busca(tmp_path):
    """A chamada que parou antes de baixar algo (argumento recusado, falha da 1ª página) não prende a pasta."""
    with pytest.raises(ConnectionError):
        _baixar(tmp_path, _Portal(falhar=(1,)), paginas=[1, 2])
    portal = _Portal()

    df = _baixar(tmp_path, portal, paginas=[1])

    assert portal.pedidas == [1]
    assert len(df) == 2


def test_coluna_de_listas_e_dicionarios_volta_como_era(tmp_path):
    def _parse_aninhado(paginas: list[dict]) -> pd.DataFrame:
        linhas = [{"id": item, "destinatarios": [{"nome": item}] if item != "doc1" else [{"nome": "x", "polo": "A"}]}
                  for p in paginas for item in p["itens"]]
        return pd.DataFrame(linhas, columns=["id", "destinatarios"])

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(None, _Portal(), _contagem, OpcoesDoLaco(
            tribunal="TESTE",
            ler_parcial=_parse_aninhado,
            sleep_time=0,
            itens_da_pagina=_itens,
            retomada=retomada,
        ))

    df = _da_pasta(tmp_path, _parse_aninhado)

    pd.testing.assert_frame_equal(df, _parse_aninhado([_pagina(n) for n in (1, 2, 3)]))
    assert df.loc[0, "destinatarios"] == [{"nome": "doc0"}]


def test_falha_ao_ler_a_pasta_nao_esconde_a_da_pagina(tmp_path, mocker):
    """A falha da página sobe no erro; a da leitura da pasta, só no acesso a ``.resultado``, com uma nota."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))
    mocker.patch.object(_tabelas, "juntar", side_effect=MemoryError("pasta grande"))

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))

    assert isinstance(erro.value.__cause__, ConnectionError)
    assert "página 3" in str(erro.value.__cause__)
    with pytest.raises(MemoryError) as leitura:
        _ = erro.value.resultado
    assert any("não pôde ser lido" in nota for nota in leitura.value.__notes__)


def test_resultado_le_a_pasta_so_no_acesso(tmp_path, mocker):
    """O erro sobe sem ler as tabelas; o primeiro acesso a ``.resultado`` as lê, e os seguintes usam a leitura."""
    juntar = mocker.spy(_tabelas, "juntar")
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))
    juntar.assert_not_called()

    primeiro = erro.value.resultado
    assert erro.value.resultado is primeiro
    assert juntar.call_count == 1
    assert list(primeiro["id"]) == ["doc0", "doc1", "doc2", "doc3"]


def test_resultado_le_a_pasta_relativa_depois_de_mudar_de_diretorio(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ColetaParcialError) as erro:
        _baixar("coleta", _Portal(falhar=(3,)))
    (tmp_path / "outro").mkdir()
    monkeypatch.chdir(tmp_path / "outro")

    assert len(erro.value.resultado) == 4


def test_resultado_preguicoso_vai_no_pickle_e_aceita_ajuste(tmp_path):
    """O ajuste de quem relança o erro espera a leitura; o pickle lê a pasta antes e leva a tabela ajustada."""
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))
    erro.value.ajustar_resultado(lambda tabela: tabela.head(1))

    clone = pickle.loads(pickle.dumps(erro.value))

    assert list(clone.resultado["id"]) == ["doc0"]
    assert list(erro.value.resultado["id"]) == ["doc0"]
    assert str(clone) == str(erro.value)


def test_pickle_com_leitura_que_falha_leva_o_erro_e_relanca_no_acesso(tmp_path, mocker):
    """A falha da leitura não derruba o pickle: a cópia leva a mensagem e a causa, e o acesso relança a leitura."""
    mocker.patch.object(_tabelas, "juntar", side_effect=OSError("arquivo truncado"))
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))

    clone = pickle.loads(pickle.dumps(erro.value))

    assert str(clone) == str(erro.value)
    assert "página 3" in str(clone.__cause__)
    with pytest.raises(OSError, match="arquivo truncado"):
        _ = clone.resultado


def test_resultado_atribuido_sem_leitura_vai_no_pickle(tmp_path):
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))
    erro.value.resultado = pd.DataFrame({"id": ["x"]})

    assert list(pickle.loads(pickle.dumps(erro.value)).resultado["id"]) == ["x"]


def test_total_que_encolheu_nao_prende_a_retomada(tmp_path):
    """Com o total menor, a página que faltava pode estar além do fim: a retomada lê o total na menor pedida."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(total=7, falhar=(4,)))  # 4 páginas; gravadas 1, 2 e 3

    portal = _Portal(total=4, falhar=(3, 4))  # agora 2 páginas: a 3 e a 4 nem existem
    with pytest.warns(UserWarning, match="mudou de 7 para 4"):
        df = _baixar(tmp_path, portal)

    assert portal.pedidas == [1, 2]  # outro total: a busca recomeça, só nas páginas de agora
    pd.testing.assert_frame_equal(df, _parse([_pagina(n, 4) for n in (1, 2)]))  # a 3 gravada sai da leitura


def test_pagina_1_fora_da_selecao_e_conferida(tmp_path):
    """Como no laço sem retomada, a página pedida que repete a ``pagina_1`` levanta."""
    class _Ignora(_Portal):
        def __call__(self, pagina: int) -> dict:
            return {**_pagina(1), "pagina": pagina}

    inp = _Entrada(retomada=tmp_path, paginas=[2])
    with pytest.raises(PaginaInesperadaError), abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(inp.paginas_normalizadas, _Ignora(), _contagem, OpcoesDoLaco(
            tribunal="TESTE",
            ler_parcial=_parse,
            sleep_time=0,
            pagina_1=_pagina(1),
            itens_da_pagina=_itens,
            retomada=retomada,
        ))


def _laco(retomada, portal: _Portal, parse=_parse) -> None:
    baixar_paginas_pedidas(
        None, portal, _contagem, OpcoesDoLaco(
            tribunal="TESTE",
            ler_parcial=parse,
            sleep_time=0,
            itens_da_pagina=_itens,
            retomada=retomada,
        ),
    )


def test_partes_separam_paginas_e_totais_e_a_tabela_as_junta_na_ordem(tmp_path):
    """Cada parte (lista do índice) tem os seus totais e páginas; a pasta as junta na ordem."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        _laco(retomada.parte("Eletrônicos"), _Portal(total=3))
        fisicos = _Portal(total=5, falhar=(3,))
        with pytest.raises(ColetaParcialError) as erro:
            _laco(retomada.parte("Físicos"), fisicos)
        assert len(erro.value.resultado) == 3 + 4  # a pasta inteira: as duas partes
        assert retomada.parte("Eletrônicos").gravadas()
        assert not retomada.parte("Outra").gravadas()

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        eletronicos, fisicos = _Portal(total=3), _Portal(total=5)
        _laco(retomada.parte("Eletrônicos"), eletronicos)
        _laco(retomada.parte("Físicos"), fisicos)

    assert eletronicos.pedidas == []  # completa pelos totais da parte
    assert fisicos.pedidas == [1, 3]
    esperado = pd.concat([_parse([_pagina(n, 3) for n in (1, 2)]), _parse([_pagina(n) for n in (1, 2, 3)])])
    pd.testing.assert_frame_equal(_da_pasta(tmp_path, _parse), esperado.reset_index(drop=True))
    with contextlib.closing(sqlite3.connect(tmp_path / BANCO)) as con:
        partes = [linha[0] for linha in con.execute("SELECT chave FROM partes ORDER BY ordem_aparicao")]
    assert partes == ["Eletrônicos", "Físicos"]


def test_total_e_filhas_da_janela_valem_pelo_ultimo_registro(tmp_path):
    """A lista recontada e o índice relido com outra lista substituem o gravado, também na pasta reaberta."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.parte("j").parte("b").registrar_totais(None, 40)
        retomada.parte("j").registrar_filhas(["a", "b"])
        retomada.parte("j").parte("b").registrar_totais(None, 70)
        retomada.parte("j").registrar_filhas(["a", "b", "c"])

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert retomada.parte("j").parte("b").total() == 70
        assert retomada.parte("j").filhas() == ["a", "b", "c"]


def test_data_ausente_de_uma_pagina_volta_nat_ao_juntar(tmp_path):
    """A página sem a coluna de data (os eletrônicos do TJPE) volta com NaT nela, como no parse das páginas juntas."""
    def _parse_sem_data_na_2(paginas: list[dict]) -> pd.DataFrame:
        df = _parse(paginas)
        return df.drop(columns="data") if all(p["pagina"] == 2 for p in paginas) else df

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        _laco(retomada, _Portal(), _parse_sem_data_na_2)

    df = _da_pasta(tmp_path, _parse)

    assert [repr(valor) for valor in df["data"]] == ["datetime.date(2024, 1, 1)", "NaT", "NaT", "NaT",
                                                       "datetime.date(2024, 1, 1)"]


def test_coluna_datetime_em_segundos_volta_na_mesma_unidade(tmp_path):
    """A coluna ``datetime64[s]`` (o ``to_datetime`` do pandas 3) volta em segundos, e não em ns ou ms."""
    def _parse_com_hora(paginas: list[dict]) -> pd.DataFrame:
        df = _parse(paginas)
        return df.assign(hora=pd.Series(pd.to_datetime(["2025-01-15"] * len(df)), dtype="datetime64[s]"))

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        _laco(retomada, _Portal(), _parse_com_hora)

    esperado = _parse_com_hora([_pagina(n) for n in (1, 2, 3)])
    pd.testing.assert_frame_equal(_da_pasta(tmp_path, _parse), esperado)


def test_coluna_datetime_com_fuso_volta_como_era(tmp_path):
    """A coluna com fuso volta com o fuso e a unidade dela."""
    def _parse_com_fuso(paginas: list[dict]) -> pd.DataFrame:
        df = _parse(paginas)
        return df.assign(hora=pd.to_datetime(["2025-01-15T10:00"] * len(df), utc=True))

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        _laco(retomada, _Portal(), _parse_com_fuso)

    esperado = _parse_com_fuso([_pagina(n) for n in (1, 2, 3)])
    pd.testing.assert_frame_equal(_da_pasta(tmp_path, _parse), esperado)


def test_chaves_das_listas_nao_dependem_da_ordem_entre_nomes_diferentes():
    """``"A/B"`` e ``"A_B"`` dão a mesma chave simples: o sufixo vem do nome, e a ordem do índice não as troca."""
    chaves = chaves_das_listas(["A/B", "A_B", "Outra"])
    trocadas = chaves_das_listas(["A_B", "A/B", "Outra"])

    assert len(set(chaves)) == 3
    assert chaves[:2] == trocadas[1::-1]
    assert chaves[2] == "Outra"
    assert chaves_das_listas(["", ""]) == ["_", "_-2"]  # nome igual: só a posição separa


def test_chave_longa_vira_o_resumo_estavel_dela():
    """Inteiro e texto curto ficam; o texto longo (o documento inteiro) vira o sha256 dele, e o resumo não muda."""
    documento = {"processo": "0001", "ementa": "x" * 5000}
    resumo = chave_canonica(tuple(sorted(documento.items())))

    assert chave_canonica(7) == 7
    assert chave_canonica(None) is None
    assert chave_canonica("a" * LIMITE_DA_CHAVE) == "a" * LIMITE_DA_CHAVE
    assert chave_canonica(("0001", "2024-01-01")) == '["0001", "2024-01-01"]'
    assert isinstance(resumo, str)
    assert resumo.startswith("sha256:")
    assert len(resumo) == 71
    assert chave_canonica(resumo) == resumo
    # A chave longa gravada como texto (a pasta de antes da regra) dá o mesmo resumo da chave nova.
    assert chave_canonica(json.dumps(tuple(sorted(documento.items())), ensure_ascii=False)) == resumo


def test_chave_longa_vai_para_o_banco_como_o_resumo_e_volta_igual(tmp_path):
    """``gravar`` não põe a chave longa no banco, nem a que chegou sem passar por ``chaves_canonicas``."""
    longa = "texto " * 1000
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.gravar(1, _parse([_pagina(1)]), (2, ["doc0", longa]))
        gravada = retomada.gravadas()[1]

    with contextlib.closing(sqlite3.connect(tmp_path / BANCO)) as con:
        chaves_json = con.execute("SELECT chaves FROM unidades WHERE numero = 1").fetchone()[0]
    assert json.loads(chaves_json) == ["doc0", chave_canonica(longa)]
    assert len(chaves_json) < 500
    assert gravada.chaves == ("doc0", chave_canonica(longa))


def test_pasta_recusada_no_meio_da_coleta_nao_vira_coleta_parcial(tmp_path):
    """A recusa da pasta (o caminho que mudou) sobe como veio: repetir a chamada não a resolve."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.gravar(1, _parse([_pagina(1)]), (2, ["doc0", "doc1"]))
        recusa = PastaRecusadaError("use outra pasta")
        assert retomada.coleta_parcial(recusa, lambda: _parse([])) is None
        assert retomada.coleta_parcial(ConnectionError("x"), lambda: _parse([])) is not None


def test_pasta_de_outro_formato_levanta(tmp_path):
    _baixar(tmp_path, _Portal())
    gravar_meta_da_retomada(tmp_path, "formato", FORMATO + 1)

    with pytest.raises(PastaRecusadaError, match="outro formato"):
        _baixar(tmp_path, _Portal())


def _tabela(*ids: str) -> pd.DataFrame:
    return pd.DataFrame({"id": list(ids)})


def test_descartar_tira_as_unidades_da_parte_da_leitura(tmp_path):
    """A tentativa que recomeça: as unidades gravadas antes saem da tabela, e as depois valem."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        janela = retomada.parte("2024-01-01_2024-01-31")
        janela.gravar(1, _tabela("a", "b"), (2, ["a", "b"]))
        janela.gravar(2, _tabela("c"), (1, ["c"]))
        retomada.gravar(1, _tabela("raiz"), (1, ["raiz"]))
        janela.registrar_totais(None, 3)
        janela.concluir()
        assert janela.descartar() == 2
        assert janela.gravadas() == {}
        assert janela.descartar() == 0
        assert janela.total() == 3
        assert janela.concluida  # o total e a conclusão ficam
        janela.gravar(1, _tabela("x"), (1, ["x"]))

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert set(retomada.parte("2024-01-01_2024-01-31").gravadas()) == {1}
        assert set(retomada.gravadas()) == {1}  # a outra parte não muda
    # A janela apareceu antes da raiz: a leitura segue a ordem das partes.
    pd.testing.assert_frame_equal(_da_pasta(tmp_path, lambda _: _tabela()), _tabela("x", "raiz"))


def test_descartar_a_pasta_inteira_a_deixa_livre_para_outra_busca(tmp_path):
    """Sem unidades nem totais, a pasta não tem progresso a proteger."""
    with abrir_retomada(_Entrada(paginas=[1], retomada=tmp_path), tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.registrar_totais(2, 3)
        retomada.gravar(1, _tabela("a"), (1, ["a"]))
        assert retomada.descartar(incluir_subpartes=True) == 1
        assert retomada.total() is None

    outra = _Entrada(paginas=[2], retomada=tmp_path)
    with abrir_retomada(outra, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert retomada.gravadas() == {}


def test_limpar_subpartes_nao_alcanca_parte_de_nome_parecido(tmp_path):
    """O prefixo das subpartes é literal: ``_`` e ``%`` do nome e a caixa das letras não alcançam outra parte."""
    inp = _Entrada(retomada=tmp_path)
    vizinhas = ("aXb", "A_B", "a_bc", "100%x")
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        for parte in ("a_b", "100%", *vizinhas):
            retomada.parte(parte).parte("c").registrar_totais(None, 1)
            retomada.parte(parte).parte("c").gravar(1, _tabela(parte), (1, [parte]))
        assert retomada.parte("a_b").descartar(incluir_subpartes=True) == 1
        assert retomada.parte("100%").descartar(incluir_subpartes=True) == 1
        assert [parte for parte in vizinhas if retomada.parte(parte).parte("c").gravadas()] == list(vizinhas)
        assert [retomada.parte(parte).parte("c").total() for parte in vizinhas] == [1, 1, 1, 1]


def test_atualizar_total_esquece_na_pasta_os_totais_das_subpartes(tmp_path):
    """O total que mudou tira da leitura as unidades da janela e das subpartes dela, e esquece os totais delas."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.parte("j").registrar_totais(None, 3)
        retomada.parte("j").parte("a").registrar_totais(None, 2)
        retomada.parte("j").parte("b").registrar_totais(None, 0)
        retomada.parte("j").parte("a").gravar(1, _tabela("a"), (2, ["a"]))
        retomada.parte("j").gravar(1, _tabela("j"), (1, ["j"]))
        assert retomada.parte("j").atualizar_total(3, limpar_subpartes=True) == (3, 0)
        assert retomada.parte("j").parte("a").total() == 2
        assert retomada.parte("j").atualizar_total(5, limpar_subpartes=True) == (3, 2)

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert retomada.parte("j").total() == 5
        assert retomada.parte("j").parte("a").total() is None
        assert retomada.parte("j").parte("b").total() is None
        assert retomada.parte("j").gravadas() == {}
        assert retomada.parte("j").parte("a").gravadas() == {}
        assert retomada.parte("k").atualizar_total(1) == (None, 0)
        assert retomada.parte("k").total() == 1
