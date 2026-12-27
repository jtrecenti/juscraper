"""Peças baixadas com a consulta (``core/pecas.py``): laço, encerramento e aviso."""
from __future__ import annotations

import errno
import logging
from typing import Any

import pytest
import requests

from juscraper.core.download import erro_de_gravacao
from juscraper.core.exceptions import BotChallengeBlockedError, ExtraAusenteError, PaginaInesperadaError
from juscraper.core.failures import MOTIVO_RESPOSTA_INESPERADA
from juscraper.core.pecas import (
    ConsultaComPecas,
    Peca,
    PecasEncerradasError,
    avisar_falhas_de_pecas,
    baixar_pecas,
    encerrar_pecas,
)
from tests._helpers import load_sample_bytes

LOGGER = logging.getLogger("juscraper.teste")


@pytest.mark.parametrize(
    ("exc", "motivo"),
    [
        pytest.param(
            erro_de_gravacao(OSError(errno.ENOSPC, "No space left on device")), "erro_de_gravacao", id="disco-cheio"
        ),
        pytest.param(
            BotChallengeBlockedError("TRF5", "bloqueado", bot_manager="Akamai"), "bloqueio_anti_bot", id="bloqueio"
        ),
    ],
)
def test_encerrar_pecas_tira_o_motivo_da_excecao(exc, motivo, caplog):
    """A peça da vez e as seguintes entram nas falhas com o motivo da exceção, que vira o da consulta."""
    parcial = ConsultaComPecas("<html/>", None, ["a.html"], [{"id": "x", "motivo_falha": "timeout"}])

    with caplog.at_level("WARNING", logger=LOGGER.name):
        consulta = encerrar_pecas(parcial, ["b", "c"], exc, rotulo="TRF5, processo 123", logger=LOGGER)

    assert consulta == ConsultaComPecas(
        "<html/>",
        motivo,
        ["a.html"],
        [
            {"id": "x", "motivo_falha": "timeout"},
            {"id": "b", "motivo_falha": motivo},
            {"id": "c", "motivo_falha": motivo},
        ],
        encerradas=2,
    )
    assert f"TRF5, processo 123: {motivo} na peça b" in caplog.text


def test_avisar_falhas_de_pecas_deixa_de_fora_as_encerradas():
    """As encerradas já estão no aviso do processo; o das peças cita só as que falharam sozinhas."""
    consultas = [
        ConsultaComPecas(
            None, "erro_de_gravacao", [],
            [{"id": "x", "motivo_falha": "timeout"}, {"id": "y", "motivo_falha": "erro_de_gravacao"}],
            encerradas=1,
        ),
        ConsultaComPecas(None, "erro_de_gravacao", [], [{"id": "z", "motivo_falha": "erro_de_gravacao"}], 1),
    ]

    with pytest.warns(UserWarning, match="download") as avisos:
        avisar_falhas_de_pecas(["1", "2"], consultas, "TRF5Scraper.cpopg")

    (aviso,) = avisos
    assert str(aviso.message) == (
        "TRF5Scraper.cpopg: 1 download(s) de peça falharam. Falhas: processo 1, peça x: timeout. "
        "As peças que faltam estão na coluna pecas_falhas."
    )


def test_avisar_falhas_de_pecas_so_com_encerradas_nao_avisa(recwarn):
    consulta = ConsultaComPecas(None, "bloqueio_anti_bot", [], [{"id": "z", "motivo_falha": "bloqueio_anti_bot"}], 1)
    avisar_falhas_de_pecas(["1"], [consulta], "TRF5Scraper.cpopg")
    assert not recwarn.list


def _pedir(conteudo=b"%PDF-1.7", erro=None, pedidas=None, id_peca=None):
    def pedir():
        if pedidas is not None:
            pedidas.append(id_peca)
        if erro is not None:
            raise erro
        return conteudo
    return pedir


def test_baixar_pecas_segue_depois_da_peca_que_falha(tmp_path, caplog):
    """O erro ao pedir uma peça fica só nela, com o motivo da exceção; a falha devolvida e a pronta também."""
    pecas: list[Peca | dict[str, Any]] = [
        Peca("a", tmp_path / "p" / "a.pdf", _pedir(erro=requests.exceptions.ReadTimeout("lento"))),
        Peca("b", tmp_path / "p" / "b.pdf", _pedir({"id": "b", "motivo_falha": "resposta_inesperada"})),
        {"id": "../x", "motivo_falha": "resposta_inesperada"},
        Peca("c", tmp_path / "p" / "c.pdf", _pedir(b"%PDF-1.7 c")),
    ]

    with caplog.at_level("WARNING", logger=LOGGER.name):
        consulta = baixar_pecas("<html/>", pecas, rotulo="TRF5, processo 1", logger=LOGGER)

    assert consulta == ConsultaComPecas(
        "<html/>", None, [str(tmp_path / "p" / "c.pdf")],
        [
            {"id": "a", "motivo_falha": "timeout"},
            {"id": "b", "motivo_falha": "resposta_inesperada"},
            {"id": "../x", "motivo_falha": "resposta_inesperada"},
        ],
        passageira="timeout",
    )
    assert (tmp_path / "p" / "c.pdf").read_bytes() == b"%PDF-1.7 c"
    assert "Erro ao baixar peça a (TRF5, processo 1)" in caplog.text


def test_baixar_pecas_para_no_bloqueio_e_no_erro_ao_gravar(tmp_path):
    """O bloqueio ao pedir e o erro ao gravar encerram a peça da vez e as seguintes, sem pedi-las."""
    arquivo = tmp_path / "arquivo"
    arquivo.write_text("", encoding="utf-8")
    pedidas: list[str] = []

    pecas = [
        Peca("a", arquivo / "a.pdf", _pedir(pedidas=pedidas, id_peca="a")),
        Peca("b", tmp_path / "b.pdf", _pedir(pedidas=pedidas, id_peca="b")),
    ]
    gravacao = baixar_pecas(None, pecas, rotulo="TRF5, processo 1", logger=LOGGER)
    bloqueio = baixar_pecas(
        None,
        [
            Peca(
                "x",
                tmp_path / "x.pdf",
                _pedir(erro=BotChallengeBlockedError("TRF5", "bloqueado", bot_manager="Akamai")),
            ),
            Peca("y", tmp_path / "y.pdf", _pedir()),
        ],
        rotulo="TRF5, processo 2", logger=LOGGER,
    )

    assert pedidas == ["a"]
    assert gravacao == ConsultaComPecas(
        None, "erro_de_gravacao", [],
        [{"id": "a", "motivo_falha": "erro_de_gravacao"}, {"id": "b", "motivo_falha": "erro_de_gravacao"}], 2,
    )
    assert bloqueio == ConsultaComPecas(
        None, "bloqueio_anti_bot", [],
        [{"id": "x", "motivo_falha": "bloqueio_anti_bot"}, {"id": "y", "motivo_falha": "bloqueio_anti_bot"}], 2,
    )


class _SessaoMorta(PecasEncerradasError):
    """Como a ``SessaoRenovadaExpiradaError`` do ``_trf``: o motivo dela vale para as peças seguintes."""

    motivo = MOTIVO_RESPOSTA_INESPERADA


def test_baixar_pecas_para_no_erro_que_a_familia_diz_valer_para_as_seguintes(tmp_path):
    """O ``PecasEncerradasError`` encerra a peça da vez e as seguintes, sem pedi-las, com o motivo dele.

    O motivo (``resposta_inesperada``) é passageiro e fica no processo, para
    a retomada pedi-lo de novo. A página inesperada sem a base fica só na
    peça.
    """
    pedidas: list[str] = []
    morta = _SessaoMorta("expirou de novo")
    sozinha = PaginaInesperadaError("outra página", tribunal="TRF5", etapa="peça")
    pecas = [
        Peca("a", tmp_path / "a.html", _pedir(erro=sozinha, pedidas=pedidas, id_peca="a")),
        Peca("b", tmp_path / "b.html", _pedir(erro=morta, pedidas=pedidas, id_peca="b")),
        Peca("c", tmp_path / "c.html", _pedir(pedidas=pedidas, id_peca="c")),
    ]

    consulta = baixar_pecas(None, pecas, rotulo="TRF5, processo 1", logger=LOGGER)

    assert pedidas == ["a", "b"]
    assert consulta == ConsultaComPecas(
        None, "resposta_inesperada", [], [{"id": i, "motivo_falha": "resposta_inesperada"} for i in "abc"], 2,
    )
    assert consulta.motivo_na_pasta() == "resposta_inesperada"


def test_baixar_pecas_deixa_subir_o_extra_ausente(tmp_path):
    """O extra ausente e a instalação quebrada interrompem: nenhuma peça seguinte passaria."""
    extra = ExtraAusenteError("curl_cffi", "tls", uso="o download das peças", tribunal="TRF3")
    for erro in (extra, ImportError("x")):
        with pytest.raises(ImportError) as capturado:
            baixar_pecas(
                None, [Peca("a", tmp_path / "a.pdf", _pedir(erro=erro))], rotulo="TRF3, processo 1", logger=LOGGER
            )
        assert capturado.value is erro


def test_baixar_pecas_nao_pede_a_peca_que_ja_esta_no_destino(tmp_path):
    """O PDF já baixado (cabeçalho ``%PDF-``) e o HTML não vazio entram em ``pecas`` sem pedido.

    O PDF vazio ou que é uma página HTML, e o HTML vazio, contam como não
    baixados: são pedidos e regravados.
    """
    pdf_real = load_sample_bytes("trf1", "cpopg_pecas/documento.pdf")
    destinos = {
        "pdf": (tmp_path / "pdf.pdf", pdf_real),
        "html": (tmp_path / "html.html", b"<html>despacho</html>"),
        "pdf_vazio": (tmp_path / "pdf_vazio.pdf", b""),
        "pdf_html": (tmp_path / "pdf_html.pdf", b"<html>erro</html>"),
        "html_vazio": (tmp_path / "html_vazio.html", b""),
    }
    for destino, conteudo in destinos.values():
        destino.write_bytes(conteudo)
    pedidas: list[object] = []
    novo = {"pdf_vazio": pdf_real, "pdf_html": pdf_real, "html_vazio": b"<html>novo</html>"}
    pecas = [
        Peca(id_peca, destino, _pedir(novo.get(id_peca, b"nunca"), pedidas=pedidas, id_peca=id_peca))
        for id_peca, (destino, _) in destinos.items()
    ]

    consulta = baixar_pecas(None, pecas, rotulo="TRF1, processo 1", logger=LOGGER)

    assert pedidas == ["pdf_vazio", "pdf_html", "html_vazio"]
    assert consulta == ConsultaComPecas(None, None, [str(d) for d, _ in destinos.values()], [])
    assert destinos["pdf"][0].read_bytes() == pdf_real
    assert destinos["html"][0].read_bytes() == b"<html>despacho</html>"
    for id_peca, conteudo in novo.items():
        assert destinos[id_peca][0].read_bytes() == conteudo


def test_passageira_e_a_primeira_peca_pedida_que_falhou_por_motivo_passageiro(tmp_path):
    """A falha pronta (sem pedido) e a definitiva não fazem a retomada pedir o processo de novo; a passageira faz.

    Pedir de novo a peça cujo id não serve para nome de arquivo daria o mesmo
    id, e o processo voltaria a cada retomada sem nunca ficar pronto.
    """
    pronta = {"id": "../x", "motivo_falha": "resposta_inesperada"}
    definitiva = Peca("a", tmp_path / "a.pdf", _pedir({"id": "a", "motivo_falha": "nao_encontrado"}))
    passageira = Peca("b", tmp_path / "b.pdf", _pedir(erro=requests.exceptions.ReadTimeout("lento")))

    sem_passageira = baixar_pecas(None, [pronta, definitiva], rotulo="TRF1, processo 1", logger=LOGGER)
    com_passageira = baixar_pecas(None, [pronta, definitiva, passageira], rotulo="TRF1, processo 1", logger=LOGGER)

    assert sem_passageira.passageira is None
    assert sem_passageira.motivo_na_pasta() is None
    assert com_passageira.passageira == "timeout"
    assert com_passageira.motivo_na_pasta() == "timeout"


def test_motivo_na_pasta_do_processo_vale_sobre_o_da_peca():
    consulta = ConsultaComPecas(None, "bloqueio_anti_bot", [], [], 1, "timeout")
    assert consulta.motivo_na_pasta() == "bloqueio_anti_bot"


def test_motivo_na_pasta_da_falha_passageira_vale_sobre_o_definitivo():
    """O ``nao_encontrado`` de quem só consultou parte das fontes não pode ficar definitivo na pasta."""
    assert ConsultaComPecas(None, "nao_encontrado", [], [], 0, "sem_consulta").motivo_na_pasta() == "sem_consulta"
    assert ConsultaComPecas(None, "nao_encontrado", [], []).motivo_na_pasta() == "nao_encontrado"


def test_encerramento_deixa_em_pecas_as_seguintes_que_ja_estao_no_destino(tmp_path):
    """O bloqueio na peça da vez encerra as seguintes, salvo as que já estão no disco, que não precisam de pedido."""
    pdf = load_sample_bytes("trf1", "cpopg_pecas/documento.pdf")
    (tmp_path / "b.pdf").write_bytes(pdf)
    pecas: list[Peca | dict[str, Any]] = [
        Peca("a", tmp_path / "a.pdf", _pedir(erro=BotChallengeBlockedError("TRF1", "bloqueado", bot_manager="Akamai"))),
        Peca("b", tmp_path / "b.pdf", _pedir()),
        Peca("c", tmp_path / "c.pdf", _pedir()),
    ]

    consulta = baixar_pecas(None, pecas, rotulo="TRF1, processo 1", logger=LOGGER)

    assert consulta == ConsultaComPecas(
        None, "bloqueio_anti_bot", [str(tmp_path / "b.pdf")],
        [{"id": "a", "motivo_falha": "bloqueio_anti_bot"}, {"id": "c", "motivo_falha": "bloqueio_anti_bot"}], 2,
    )
