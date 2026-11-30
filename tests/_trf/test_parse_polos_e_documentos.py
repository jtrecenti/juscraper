"""Partes de cada polo e documentos juntados no detalhe do PJe ConsultaPública.

Os samples são detalhes reais do TRF5, do TJPE e do TRF3 de antes da API
(``tests/_trf/samples``). Cada polo é uma tabela própria
(``processoPartesPoloAtivoResumidoList`` e ``...PassivoResumidoList``) com o
participante e a situação nas duas últimas células de cada linha.
"""

from __future__ import annotations

import pytest

from juscraper.courts._trf.parse import parse_detail
from tests._helpers import load_sample_bytes

Linha = dict[str, str | None]


def _detalhe(tribunal: str, nome: str) -> dict:
    return parse_detail(load_sample_bytes(tribunal, f"cpopg/{nome}").decode("latin-1"))


def _parte(participante: str) -> Linha:
    return {"participante": participante, "situacao": "Ativo"}


@pytest.mark.parametrize(
    ("tribunal", "nome", "ativo", "passivo"),
    [
        pytest.param(
            "trf5",
            "detail_normal.html",
            [
                _parte("CONSELHO REGIONAL DE ODONTOLOGIA (RECLAMANTE)"),
                _parte("DEBORA SERAFIM DA SILVA BARBOSA - OAB AL18880 - CPF: 124.519.994-38 (ADVOGADO)"),
            ],
            [_parte("NADIR BARBOSA DE ALMEIDA - CPF: 678.266.364-34 (RECLAMADO)")],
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
            id="tjpe",
        ),
        pytest.param(
            "_trf",
            "detail_paginated.html",
            [
                _parte("C. D. S. N. - CPF: 587.XXX.XXX-XX (EXEQUENTE)"),
                _parte("CAROLINA FUSSI - OAB SP238966 - CPF: 213.XXX.XXX-XX (ADVOGADO)"),
            ],
            [
                _parte(
                    "UNIÃO FEDERAL - CNPJ: 26.9XX.XXX/XXXX-XX (EXECUTADO) Procuradoria-Regional da União da 3ª Região"
                )
            ],
            id="trf3-jsf",
        ),
    ],
)
def test_polos_trazem_participante_e_situacao_de_cada_linha(
    tribunal: str, nome: str, ativo: list[Linha], passivo: list[Linha]
) -> None:
    """Cada polo sai da própria tabela, uma parte por linha, com a situação da última célula."""
    registro = _detalhe(tribunal, nome)

    assert registro["polo_ativo"] == ativo
    assert registro["polo_passivo"] == passivo


@pytest.mark.parametrize(
    ("tribunal", "documentos"),
    [
        pytest.param(
            "trf5",
            [{"id": None, "data": None, "descricao": "19/02/2026 14:26:35 - Sentença (Sentença)"}],
            id="trf5",
        ),
        pytest.param(
            "tjpe",
            [
                {"id": None, "data": None, "descricao": "15/07/2021 02:06:21 - Despacho (Despacho)"},
                {"id": None, "data": None, "descricao": "11/06/2021 09:04:03 - Despacho (Despacho)"},
            ],
            id="tjpe",
        ),
        pytest.param(
            "_trf",
            [
                {"id": "578698643", "data": "2026-04-29 12:37:07.255", "descricao": "Despacho (Despacho)"},
                {"id": "521160686", "data": "2026-01-13 18:17:14.295", "descricao": "Despacho (Despacho)"},
            ],
            id="trf3-jsf",
        ),
    ],
)
def test_documentos_saem_um_por_linha_sem_o_rotulo_do_link(tribunal: str, documentos: list[Linha]) -> None:
    """Um documento por linha da tabela, sem o ``Visualizar documentos`` do link e sem linha a mais."""
    assert _detalhe(tribunal, "detail_normal.html")["documentos"] == documentos
