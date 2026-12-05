"""Peças baixadas com a consulta (``core/pecas.py``): encerramento e aviso."""
from __future__ import annotations

import errno
import logging

import pytest

from juscraper.core.download import erro_de_gravacao
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.pecas import ConsultaComPecas, avisar_falhas_de_pecas, encerrar_pecas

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
