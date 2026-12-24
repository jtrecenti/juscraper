"""Movimentações do detalhe do PJe ConsultaPública: data, descrição e documento de cada linha.

Cada linha da tabela ``processoEvento`` traz a movimentação na primeira célula
(``dd/mm/aaaa hh:mm:ss - descrição``) e, na segunda, o documento ligado a ela,
vazia na maioria das linhas. A data sai em ``data`` (``date``) e, com a hora, em
``data_hora`` (``datetime``). Os samples são detalhes reais do TRF5 e do TJPE.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from juscraper.courts._trf.parse import parse_detail
from tests._trf._samples import cpopg_html

Mov = dict[str, Any]


def _mov(data_hora: str | None, descricao: str, documento: str | None = None) -> Mov:
    """A movimentação esperada, com ``data_hora`` no formato da página (``dd/mm/aaaa hh:mm:ss``)."""
    dia, hora = data_hora.split() if data_hora else ("", "")
    momento = datetime.fromisoformat(f"{dia[6:]}-{dia[3:5]}-{dia[:2]}T{hora}") if data_hora else None
    data = momento.date() if momento else None
    return {"data": data, "data_hora": momento, "descricao": descricao, "documento": documento}


CASOS = [
    pytest.param(
        "trf5",
        15,
        _mov("10/04/2026 15:13:41", "Arquivado Definitivamente"),
        [
            _mov(
                "23/02/2026 00:19:36", "Publicado Sentença em 23/02/2026.", "19/02/2026 14:26:41 - Sentença (Sentença)"
            ),
            _mov(
                "21/02/2026 00:29:17",
                "Disponibilizado no DJ Eletrônico em 20/02/2026",
                "19/02/2026 14:26:41 - Sentença (Sentença)",
            ),
            _mov(
                "19/02/2026 14:26:42",
                "Expedida/certificada a comunicação eletrôinica",  # grafia da fonte
                "19/02/2026 14:26:35 - Sentença (Sentença)",
            ),
            _mov("19/02/2026 14:26:35", "Homologada a Transação", "19/02/2026 14:26:35 - Sentença (Sentença)"),
        ],
        id="trf5",
    ),
    pytest.param(
        "tjpe",
        7,
        _mov("25/05/2023 13:15:23", "Arquivado Definitivamente"),
        [
            _mov(
                "15/07/2021 02:06:21",
                "Proferido despacho de mero expediente",
                "15/07/2021 02:06:21 - Despacho (Despacho)",
            ),
            _mov(
                "11/06/2021 09:04:03",
                "Proferido despacho de mero expediente",
                "11/06/2021 09:04:03 - Despacho (Despacho)",
            ),
        ],
        id="tjpe",
    ),
]


@pytest.mark.parametrize(("tribunal", "n_movs", "primeira", "com_documento"), CASOS)
def test_movimentacoes_trazem_data_descricao_e_documento(
    tribunal: str, n_movs: int, primeira: Mov, com_documento: list[Mov]
) -> None:
    """Cada linha sai com a data, a descrição e o documento da segunda célula, ``None`` quando ela vem vazia."""
    movimentacoes = parse_detail(cpopg_html(tribunal, "detail_normal.html"))["movimentacoes"]

    assert len(movimentacoes) == n_movs
    assert movimentacoes[0] == primeira
    assert [mov for mov in movimentacoes if mov["documento"] is not None] == com_documento


def test_movimentacao_fora_do_formato_guarda_o_texto_inteiro() -> None:
    """A linha sem ``dd/mm/aaaa hh:mm:ss - `` sai com ``data`` ``None`` e o texto todo em ``descricao``.

    O detalhe real do TRF5 tem a primeira movimentação reescrita sem a data
    na frente; as outras linhas continuam lidas normalmente.
    """
    detalhe = cpopg_html("trf5", "detail_normal.html").replace(
        "10/04/2026 15:13:41 - Arquivado Definitivamente", "Arquivado Definitivamente em 10/04/2026"
    )

    movimentacoes = parse_detail(detalhe)["movimentacoes"]

    assert movimentacoes[0] == _mov(None, "Arquivado Definitivamente em 10/04/2026")
    segunda = _mov("16/03/2026 04:23:15", "Decorrido prazo de Parte Ficticia 1 em 13/03/2026 23:59.")
    assert movimentacoes[1] == segunda
    assert len(movimentacoes) == 15
