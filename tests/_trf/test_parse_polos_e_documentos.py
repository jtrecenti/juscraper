"""Partes de cada polo e documentos juntados no detalhe do PJe ConsultaPública.

Os samples são detalhes reais do TRF5, do TJPE e do TRF3 de antes da API
(``tests/_trf/samples``). Cada polo é uma tabela própria
(``processoPartesPoloAtivoResumidoList`` e ``...PassivoResumidoList``), como os
outros interessados (``processoParteOutrosInteressadosResumidoList``), com o
participante e a situação nas duas últimas células de cada linha.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from juscraper.courts._trf.parse import parse_detail
from tests._trf._samples import cpopg_html

Linha = dict[str, str | None]


def _detalhe(tribunal: str, nome: str) -> dict:
    return parse_detail(cpopg_html(tribunal, nome))


def _parte(participante: str) -> Linha:
    return {"participante": participante, "situacao": "Ativo"}


@pytest.mark.parametrize(
    ("tribunal", "nome", "ativo", "passivo", "outros"),
    [
        pytest.param(
            "trf5",
            "detail_normal.html",
            [
                _parte("CONSELHO REGIONAL DE ODONTOLOGIA (RECLAMANTE)"),
                _parte("Advogado Ficticio 1 - OAB AL00000 - CPF: 000.000.000-00 (ADVOGADO)"),
            ],
            [_parte("Parte Ficticia 1 - CPF: 000.000.000-00 (RECLAMADO)")],
            [],
            id="trf5",
        ),
        pytest.param(
            "tjpe",
            "detail_normal.html",
            [
                _parte(
                    "PREFEITURA MUNICIPAL DO CABO DE SANTO AGOSTINHO - CNPJ: 11.294.402/0001-62 (ESPÓLIO) "
                    "PGM - PROCURADORIA GERAL DO MUNICIPIO DO CABO DE SANTO AGOSTINHO"
                )
            ],
            [_parte("PANIFICADORA OLIVEIRA LTDA - ME - CNPJ: 10.249.263/0001-92 (ESPÓLIO)")],
            [],
            id="tjpe",
        ),
        pytest.param(
            "_trf",
            "detail_paginated.html",
            [
                _parte("C. D. S. N. - CPF: 000.XXX.XXX-XX (EXEQUENTE)"),
                _parte("Advogado Ficticio 1 - OAB SP000000 - CPF: 000.XXX.XXX-XX (ADVOGADO)"),
            ],
            [
                _parte(
                    "UNIÃO FEDERAL - CNPJ: 26.9XX.XXX/XXXX-XX (EXECUTADO) Procuradoria-Regional da União da 3ª Região"
                )
            ],
            [
                _parte(
                    "MINISTERIO PUBLICO FEDERAL - PR/SP - CNPJ: 26.989.715/0031-28 (FISCAL DA LEI) "
                    "Procuradoria Regional da República da 3ª Região"
                )
            ],
            id="trf3-jsf",
        ),
    ],
)
def test_polos_trazem_participante_e_situacao_de_cada_linha(
    tribunal: str, nome: str, ativo: list[Linha], passivo: list[Linha], outros: list[Linha]
) -> None:
    """Cada polo sai da própria tabela, uma parte por linha, com a situação da última célula."""
    registro = _detalhe(tribunal, nome)

    assert registro["polo_ativo"] == ativo
    assert registro["polo_passivo"] == passivo
    assert registro["outros_interessados"] == outros


def _documento(id_documento: str | None, data_hora: datetime, descricao: str) -> dict[str, Any]:
    return {"id": id_documento, "data": data_hora.date(), "data_hora": data_hora, "descricao": descricao}


@pytest.mark.parametrize(
    ("tribunal", "documentos"),
    [
        pytest.param(
            "trf5",
            [_documento(None, datetime.fromisoformat("2026-02-19T14:26:35"), "Sentença (Sentença)")],
            id="trf5",
        ),
        pytest.param(
            "tjpe",
            [
                _documento(None, datetime.fromisoformat("2021-07-15T02:06:21"), "Despacho (Despacho)"),
                _documento(None, datetime.fromisoformat("2021-06-11T09:04:03"), "Despacho (Despacho)"),
            ],
            id="tjpe",
        ),
        pytest.param(
            "_trf",
            [
                _documento("578698643", datetime.fromisoformat("2026-04-29T12:37:07.255000"), "Despacho (Despacho)"),
                _documento("521160686", datetime.fromisoformat("2026-01-13T18:17:14.295000"), "Despacho (Despacho)"),
            ],
            id="trf3-jsf",
        ),
    ],
)
def test_documentos_saem_um_por_linha_sem_o_rotulo_do_link(tribunal: str, documentos: list[dict[str, Any]]) -> None:
    """Um documento por linha da tabela, sem o ``Visualizar documentos`` do link e sem linha a mais.

    A data, no começo da linha (``dd/mm/aaaa hh:mm:ss -``) ou depois do ``ID:``
    (``aaaa-mm-dd hh:mm:ss.fff``), sai em ``data`` e ``data_hora``.
    """
    assert _detalhe(tribunal, "detail_normal.html")["documentos"] == documentos
