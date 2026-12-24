"""O motor da retomada com as três unidades de progresso e o que vale para todas.

Página: ``tests/utils/test_retomada.py``. Aqui, o item (``consultar_em_lote``),
o cursor (``Retomada.retomar_cursor``, ``concluir``), a pasta livre (com o manifesto
temporário que sobra), a trava e a conversão da falha em coleta parcial por
``abrir_retomada``.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError, ExtraAusenteError, PastaRecusadaError
from juscraper.core.failures import MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_NAO_ENCONTRADO, notas_do_erro
from juscraper.schemas import RetomadaMixin
from juscraper.utils.consulta_em_lote import LoteDeItens, LoteEncerradoError, consultar_em_lote
from juscraper.utils.pagination import baixar_com_retomada, identidade_da_busca, tabela_da_retomada
from juscraper.utils.pagination.pasta import BANCO, TRAVA, arquivos_alheios
from juscraper.utils.pagination.retomada import ExtrasDaUnidade, OpcoesDaPasta, Retomada, abrir_retomada


class _Lote(RetomadaMixin):
    processos: list[str]


@dataclass
class _Consulta:
    cnj: str
    motivo: str | None


def _falha(_processo: str, motivo: str | None) -> _Consulta:
    return _Consulta("?", motivo)


def _tabela(cnj: str, consulta: _Consulta) -> pd.DataFrame:
    return pd.DataFrame([{"id_cnj": cnj, "motivo_falha": consulta.motivo}])


def _ler(consultas: list[_Consulta]) -> pd.DataFrame:
    linhas = [{"id_cnj": c.cnj, "motivo_falha": c.motivo} for c in consultas]
    return pd.DataFrame(linhas, columns=["id_cnj", "motivo_falha"])


class _Fonte:
    """Consulta de mentira: conta os pedidos, falha com o motivo de ``motivos`` e levanta em ``levantar``."""

    def __init__(self, motivos: dict[str, str] | None = None, levantar: tuple[str, ...] = ()) -> None:
        self.motivos = motivos or {}
        self.levantar = set(levantar)
        self.pedidos: list[str] = []

    def __call__(self, cnj: str) -> _Consulta:
        self.pedidos.append(cnj)
        if cnj in self.levantar:
            raise ConnectionError(cnj)
        return _Consulta(cnj, self.motivos.get(cnj))


def _baixar_lote(pasta, processos: list[str], fonte: _Fonte, encerrar=None) -> str:
    inp = _Lote(processos=processos, retomada=pasta)
    caminho = baixar_com_retomada(
        inp,
        tribunal="TESTE",
        metodo="cpopg",
        opcoes=OpcoesDaPasta(unidade="item"),
        baixar=lambda retomada: consultar_em_lote(
            inp.processos,
            LoteDeItens(fonte, _falha, sleep_time=0, encerrar=encerrar, tabela_do_item=_tabela),
            retomada=retomada,
        ),
    )
    assert isinstance(caminho, str)
    return caminho


PROCESSOS = ["a", "b", "c", "d"]


def _motivos(tabela: pd.DataFrame) -> list[str | None]:
    """A coluna de motivos com ``None`` no vazio (o pandas 3 guarda o texto nulo como ``nan``)."""
    return [m if isinstance(m, str) else None for m in tabela["motivo_falha"]]


def test_item_interrompido_retoma_sem_pedir_o_que_esta_gravado(tmp_path):
    with pytest.raises(ColetaParcialError) as erro:
        _baixar_lote(tmp_path, PROCESSOS, _Fonte(levantar=("c",)))
    pd.testing.assert_frame_equal(erro.value.resultado, _ler([_Consulta("a", None), _Consulta("b", None)]))
    assert "2 itens" in str(erro.value)

    fonte = _Fonte()
    caminho = _baixar_lote(tmp_path, PROCESSOS, fonte)

    assert fonte.pedidos == ["c", "d"]
    lida = tabela_da_retomada(caminho, _ler, tribunal="TESTE", metodo="cpopg")
    pd.testing.assert_frame_equal(lida, _ler([_Consulta(c, None) for c in PROCESSOS]))


def test_item_com_falha_passageira_e_pedido_de_novo_e_a_definitiva_nao(tmp_path):
    _baixar_lote(tmp_path, PROCESSOS, _Fonte({"a": MOTIVO_NAO_ENCONTRADO, "b": "http_500"}))

    fonte = _Fonte()
    caminho = _baixar_lote(tmp_path, PROCESSOS, fonte)

    assert fonte.pedidos == ["b"]
    tabela = tabela_da_retomada(caminho, _ler, tribunal="TESTE", metodo="cpopg")
    assert list(tabela["id_cnj"]) == PROCESSOS
    assert _motivos(tabela) == [MOTIVO_NAO_ENCONTRADO, None, None, None]


def test_encerramento_deixa_os_seguintes_fora_da_pasta_e_a_retomada_os_pede(tmp_path):
    """O bloqueio encerra o lote com coleta parcial; os itens seguintes não vão para a pasta e voltam na retomada."""
    fonte = _Fonte({"b": MOTIVO_BLOQUEIO_ANTI_BOT})
    with pytest.raises(ColetaParcialError) as erro:
        _baixar_lote(tmp_path, PROCESSOS, fonte)
    assert fonte.pedidos == ["a", "b"]
    assert isinstance(erro.value.__cause__, LoteEncerradoError)
    assert (erro.value.__cause__.motivo, erro.value.__cause__.sem_consulta) == (MOTIVO_BLOQUEIO_ANTI_BOT, 2)
    assert _motivos(erro.value.resultado) == [None, MOTIVO_BLOQUEIO_ANTI_BOT]

    fonte = _Fonte()
    caminho = _baixar_lote(tmp_path, PROCESSOS, fonte)

    assert fonte.pedidos == ["b", "c", "d"]
    assert _motivos(tabela_da_retomada(caminho, _ler, tribunal="TESTE", metodo="cpopg")) == [None] * 4


def test_bloqueio_na_retomada_conta_apenas_os_pendentes(tmp_path):
    _baixar_lote(tmp_path, PROCESSOS, _Fonte({"a": "timeout", "c": "timeout", "d": MOTIVO_NAO_ENCONTRADO}))
    fonte = _Fonte({"a": MOTIVO_BLOQUEIO_ANTI_BOT})
    with pytest.raises(ColetaParcialError) as erro:
        _baixar_lote(tmp_path, PROCESSOS, fonte)
    assert fonte.pedidos == ["a"]
    causa = erro.value.__cause__
    assert isinstance(causa, LoteEncerradoError)
    assert causa.sem_consulta == 1
    assert _motivos(erro.value.resultado) == [MOTIVO_BLOQUEIO_ANTI_BOT, None, "timeout", MOTIVO_NAO_ENCONTRADO]


def test_item_que_o_encerramento_deixou_sem_consulta_volta_mesmo_sem_motivo(tmp_path):
    """``encerrar`` pode parar o lote numa consulta sem falha: os seguintes saem sem motivo e voltam na retomada."""
    with pytest.raises(ColetaParcialError, match="critério de encerramento, e 2 item"):
        _baixar_lote(tmp_path, PROCESSOS, _Fonte(), encerrar=lambda consultas: len(consultas) == 2)

    fonte = _Fonte()
    _baixar_lote(tmp_path, PROCESSOS, fonte)

    assert fonte.pedidos == ["c", "d"]


def test_outra_lista_de_itens_e_outra_busca(tmp_path):
    _baixar_lote(tmp_path, PROCESSOS, _Fonte())
    with pytest.raises(PastaRecusadaError, match="processos"):
        _baixar_lote(tmp_path, [*PROCESSOS, "e"], _Fonte())


def test_item_sem_retomada_nada_muda():
    fonte = _Fonte({"b": MOTIVO_BLOQUEIO_ANTI_BOT})
    consultas = consultar_em_lote(PROCESSOS, LoteDeItens(fonte, _falha, sleep_time=0))
    assert [c.motivo for c in consultas] == [None, *[MOTIVO_BLOQUEIO_ANTI_BOT] * 3]
    assert fonte.pedidos == ["a", "b"]


def test_retomada_de_item_exige_a_tabela(tmp_path):
    inp = _Lote(processos=PROCESSOS, retomada=tmp_path)
    with abrir_retomada(inp, tribunal="T", metodo="m") as retomada, pytest.raises(TypeError, match="tabela_do_item"):
        consultar_em_lote(PROCESSOS, LoteDeItens(_Fonte(), _falha, sleep_time=0), retomada=retomada)


def test_retomar_cursor_diz_de_onde_continuar_e_conclui_a_parte_sem_cursor_seguinte(tmp_path):
    """Sem unidade, (1, None); com o cursor da última, a seguinte; a última sem cursor caiu antes de concluir."""
    inp = _Lote(processos=[], retomada=tmp_path)
    with abrir_retomada(inp, tribunal="T", metodo="m", unidade="cursor") as retomada:
        assert retomada is not None
        aberta, fim = retomada.parte("aberta"), retomada.parte("fim")
        assert aberta.retomar_cursor() == (1, None)
        aberta.gravar(1, pd.DataFrame({"x": [1]}), None, extras=ExtrasDaUnidade(cursor={"search_after": [10]}))
        fim.gravar(1, pd.DataFrame({"x": [2]}), None)
        assert aberta.retomar_cursor() == (2, {"search_after": [10]})
        assert fim.retomar_cursor() is None
        assert fim.concluida


def test_cursor_guarda_a_ultima_pagina_e_o_fim_por_parte(tmp_path):
    inp = _Lote(processos=[], retomada=tmp_path)
    with abrir_retomada(inp, tribunal="T", metodo="m", unidade="cursor") as retomada:
        assert retomada is not None
        alias = retomada.parte("api_publica_tjsp")
        assert alias.retomar_cursor() == (1, None)
        alias.gravar(1, pd.DataFrame({"x": [1]}), None, extras=ExtrasDaUnidade(cursor=[10, "a"]))
        alias.gravar(2, pd.DataFrame({"x": [2]}), None, extras=ExtrasDaUnidade(cursor=[20, "b"]))
        alias.concluir()
        parte = retomada.parte("api_publica_tjmg")
        parte.gravar(1, pd.DataFrame({"x": [3]}), None, extras=ExtrasDaUnidade(cursor=[5, "c"]))

    with abrir_retomada(inp, tribunal="T", metodo="m", unidade="cursor") as retomada:
        assert retomada is not None
        gravadas = retomada.parte("api_publica_tjsp").gravadas()
        assert sorted(gravadas) == [1, 2]
        assert gravadas[2].cursor == [20, "b"]
        assert retomada.parte("api_publica_tjsp").concluida
        assert not retomada.parte("api_publica_tjmg").concluida
        assert retomada.parte("api_publica_tjmg").retomar_cursor() == (2, [5, "c"])
        assert retomada.parte("api_publica_tjmg").gravadas()[1].cursor == [5, "c"]
    assert list(tabela_da_retomada(tmp_path, lambda _: pd.DataFrame(), tribunal="T", metodo="m")["x"]) == [1, 2, 3]


def test_parte_divide_o_estado_e_so_a_pasta_aberta_libera_a_trava(tmp_path):
    inp = _Lote(processos=[], retomada=tmp_path)
    with abrir_retomada(inp, tribunal="T", metodo="m") as retomada:
        assert retomada is not None
        parte = retomada.parte("x")
        parte.registrar_totais(3, 30)
        assert parte.totais == (3, 30)
        assert retomada.totais is None
        parte.fechar()
        with pytest.raises(PastaRecusadaError, match="em uso"):
            Retomada(tmp_path, identidade_da_busca(inp, tribunal="T", metodo="m"))


def test_sobras_do_sqlite_e_trava_nao_prendem_a_pasta(tmp_path):
    """Sobras de trava ou journal do SQLite de uma sessão interrompida deixam a pasta livre."""
    (tmp_path / f"{BANCO}-wal").write_bytes(b"")
    (tmp_path / f"{BANCO}-shm").write_bytes(b"")
    (tmp_path / TRAVA).write_text("", encoding="utf-8")
    assert arquivos_alheios(tmp_path) == []

    caminho = _baixar_lote(tmp_path, PROCESSOS, _Fonte())

    assert len(tabela_da_retomada(caminho, _ler, tribunal="TESTE", metodo="cpopg")) == 4


def test_pasta_com_arquivos_alheios_levanta_com_os_nomes(tmp_path):
    for nome in ("notas.txt", "dados.csv"):
        (tmp_path / nome).write_text("x", encoding="utf-8")
    fonte = _Fonte()
    with pytest.raises(PastaRecusadaError, match=r"tem dados\.csv, notas\.txt"):
        _baixar_lote(tmp_path, PROCESSOS, fonte)
    assert fonte.pedidos == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["dados.csv", "notas.txt"]


def test_falha_fora_do_laco_com_unidade_gravada_vira_coleta_parcial(tmp_path):
    """A falha que o laço não converte (a abertura da busca, o login) sai com o que está na pasta."""
    _baixar_lote(tmp_path, PROCESSOS, _Fonte({"d": "http_500"}))
    inp = _Lote(processos=PROCESSOS, retomada=tmp_path)

    def _login_falha(_retomada):
        raise ConnectionError("login")

    with pytest.raises(ColetaParcialError) as erro:
        baixar_com_retomada(
            inp, tribunal="TESTE", metodo="cpopg", opcoes=OpcoesDaPasta(unidade="item"), baixar=_login_falha
        )
    assert isinstance(erro.value.__cause__, ConnectionError)
    assert len(erro.value.resultado) == 4


def test_interrupcao_manual_sobe_como_veio_com_a_pasta(tmp_path):
    inp = _Lote(processos=PROCESSOS, retomada=tmp_path)

    def _interrompe(_retomada):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt) as erro:
        baixar_com_retomada(inp, tribunal="TESTE", metodo="cpopg", baixar=_interrompe)
    assert any(str(tmp_path) in nota for nota in erro.value.__notes__)


def test_unidade_desconhecida_levanta(tmp_path):
    with pytest.raises(ValueError, match="unidade"), abrir_retomada(
        _Lote(processos=[], retomada=tmp_path), tribunal="T", metodo="m", unidade="janela"
    ):
        pass


def test_pasta_de_outra_unidade_e_recusada(tmp_path):
    inp = _Lote(processos=PROCESSOS, retomada=tmp_path)
    with abrir_retomada(inp, tribunal="T", metodo="m") as retomada:
        assert retomada is not None
        retomada.gravar(1, pd.DataFrame({"x": [1]}), None)
    with pytest.raises(PastaRecusadaError, match="guarda páginas, e esta coleta grava itens"), abrir_retomada(
        inp, tribunal="T", metodo="m", unidade="item"
    ):
        pass


@pytest.mark.parametrize(
    "falha",
    [
        ExtraAusenteError("curl_cffi", "tls", uso="a consulta", tribunal="TESTE"),
        ModuleNotFoundError("No module named 'greenlet'", name="greenlet"),
    ],
    ids=["extra ausente", "instalação quebrada"],
)
def test_import_que_falha_nao_vira_coleta_parcial(tmp_path, falha):
    """Repetir a chamada não instala o extra nem conserta a instalação: o erro sobe como veio, com item gravado."""
    _baixar_lote(tmp_path, PROCESSOS, _Fonte({"d": "http_500"}))
    inp = _Lote(processos=PROCESSOS, retomada=tmp_path)

    def _sem_extra(_retomada):
        raise falha

    with pytest.raises(ImportError) as erro:
        baixar_com_retomada(
            inp, tribunal="TESTE", metodo="cpopg", opcoes=OpcoesDaPasta(unidade="item"), baixar=_sem_extra
        )
    assert erro.value is falha
    assert not notas_do_erro(erro.value)
