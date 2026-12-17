"""Regressão: a família "PDPJ (API)" do helper zera o CPF que o PDPJ manda como número.

O PDPJ devolve o CPF ora como texto, ora como inteiro cru, e o inteiro perde
os zeros à esquerda. Os dados pessoais dos samples do JusBR e do PDPJ saem pelo
``preparar_pdpj`` de ``tests/fixtures/capture/_pseudonimizar.py``, chamado pelo
``dump`` do script de captura.

CPFs sintéticos: dígito verificador válido, construídos só para teste, não
pertencem a ninguém.
"""
from __future__ import annotations

import json

from tests.fixtures.capture._pseudonimizar import preparar_pdpj

_CPF_11_DIGITS = 11144477735  # 11 dígitos, DV válido
_CPF_LEADING_ZERO = 1234567890  # vale 01234567890 após zfill(11)
_NOT_A_CPF = 11144477736  # DV quebrado de propósito


def _preparado(dado: object) -> object:
    return json.loads(preparar_pdpj(json.dumps(dado)))


def test_cpf_inteiro_em_qualquer_campo_e_zerado() -> None:
    assert _preparado({"qualquerChave": _CPF_11_DIGITS}) == {"qualquerChave": 0}
    assert _preparado({"login": _CPF_LEADING_ZERO}) == {"login": 0}


def test_numero_ao_lado_de_tipo_cpf_e_zerado_mesmo_sem_dv() -> None:
    # Forma real do PDPJ: cadastroReceitaFederal: {"tipo": "CPF", "numero": <int>}.
    assert _preparado({"tipo": "CPF", "numero": _NOT_A_CPF}) == {"tipo": "CPF", "numero": 0}


def test_id_numerico_comum_fica() -> None:
    assert _preparado({"idCodex": _NOT_A_CPF, "total": 42}) == {"idCodex": _NOT_A_CPF, "total": 42}


def test_cpf_em_texto_e_campos_pessoais_saem() -> None:
    texto = preparar_pdpj(
        json.dumps({"campo": "11144477735", "email": "fulana@exemplo.com", "endereco": "Rua X, 1", "cep": "01001000"})
    )

    assert json.loads(texto) == {"campo": "00000000000", "email": "REDACTED", "endereco": "REDACTED", "cep": "00000000"}


def test_preparar_de_novo_nao_muda_nada() -> None:
    uma_vez = preparar_pdpj(json.dumps({"tipo": "CPF", "numero": "11144477735", "email": "x@y.com"}))

    assert preparar_pdpj(uma_vez) == uma_vez


def test_oab_em_campo_e_em_texto_e_zerada() -> None:
    texto = preparar_pdpj(json.dumps({"oab": "SP123456", "numeroOab": 123456, "nome": "FULANA (SP123456)"}))

    assert json.loads(texto) == {"oab": "REDACTED", "numeroOab": 0, "nome": "FULANA (SP000000)"}
