"""Peças baixadas com a consulta (``core/pecas.py``): laço, encerramento e aviso."""
from __future__ import annotations

import errno
import logging

import pytest
import requests

from juscraper.core.download import erro_de_gravacao
from juscraper.core.exceptions import BotChallengeBlockedError, ExtraAusenteError
from juscraper.core.pecas import ConsultaComPecas, avisar_falhas_de_pecas, baixar_pecas, encerrar_pecas

LOGGER = logging.getLogger("juscraper.teste")


@pytest.mark.parametrize(
    ("exc", "motivo"),
    [
        pytest.param(
            erro_de_gravacao(OSError(errno.ENOSPC, "No space left on device")), "erro_de_gravacao", id="disco-cheio"
        ),
        pytest.param(BotChallengeBlockedError("TRF5", "bloqueado"), "bloqueio_anti_bot", id="bloqueio"),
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


def _peca(conteudo=b"pdf", erro=None):
    def pedir():
        if erro is not None:
            raise erro
        return conteudo
    return pedir


def test_baixar_pecas_segue_depois_da_peca_que_falha(tmp_path, caplog):
    """O erro ao pedir uma peça fica só nela, com o motivo da exceção; a falha devolvida também."""
    pecas = [
        ("a", _peca(erro=requests.exceptions.ReadTimeout("lento"))),
        ("b", _peca({"id": "b", "motivo_falha": "resposta_inesperada"})),
        ("c", _peca((tmp_path / "p" / "c.pdf", b"pdf"))),
    ]

    with caplog.at_level("WARNING", logger=LOGGER.name):
        consulta = baixar_pecas("<html/>", pecas, rotulo="TRF5, processo 1", logger=LOGGER)

    assert consulta == ConsultaComPecas(
        "<html/>", None, [str(tmp_path / "p" / "c.pdf")],
        [{"id": "a", "motivo_falha": "timeout"}, {"id": "b", "motivo_falha": "resposta_inesperada"}],
    )
    assert (tmp_path / "p" / "c.pdf").read_bytes() == b"pdf"
    assert "Erro ao baixar peça a (TRF5, processo 1)" in caplog.text


def test_baixar_pecas_para_no_bloqueio_e_no_erro_ao_gravar(tmp_path):
    """O bloqueio ao pedir e o erro ao gravar encerram a peça da vez e as seguintes, sem pedi-las."""
    arquivo = tmp_path / "arquivo"
    arquivo.write_text("")
    pedidas = []

    def contar(id_peca, resultado):
        def pedir():
            pedidas.append(id_peca)
            return resultado
        return pedir

    pecas = [("a", contar("a", (arquivo / "a.pdf", b"pdf"))), ("b", contar("b", (tmp_path / "b.pdf", b"pdf")))]
    gravacao = baixar_pecas(None, pecas, rotulo="TRF5, processo 1", logger=LOGGER)
    bloqueio = baixar_pecas(
        None, [("x", _peca(erro=BotChallengeBlockedError("TRF5", "bloqueado"))), ("y", _peca())],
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


def test_baixar_pecas_deixa_subir_o_extra_ausente():
    """Só o extra ausente interrompe; outro ``ImportError`` fica na peça, como as falhas inesperadas."""
    extra = ExtraAusenteError("curl_cffi", "tls", uso="o download das peças", tribunal="TRF3")
    with pytest.raises(ExtraAusenteError):
        baixar_pecas(None, [("a", _peca(erro=extra))], rotulo="TRF3, processo 1", logger=LOGGER)

    consulta = baixar_pecas(None, [("a", _peca(erro=ImportError("x")))], rotulo="TRF3, processo 1", logger=LOGGER)
    assert consulta.pecas_falhas == [{"id": "a", "motivo_falha": "resposta_inesperada"}]
