"""Testes para utilitários de número CNJ."""
from typing import Any

import pytest

from juscraper.common.cnj import (
    CNJ_FORMATADO_RE,
    TRIBUNAL_DO_SEGMENTO,
    clean_cnj,
    cnj_formatado,
    comecou_no_tribunal,
    format_cnj,
    split_cnj,
    tribunal_do_cnj,
)


class TestCleanCnj:
    def test_remove_dots_and_dashes(self):
        assert clean_cnj("0003325-88.2014.8.01.0001") == "00033258820148010001"

    def test_already_clean(self):
        assert clean_cnj("00033258820148010001") == "00033258820148010001"

    def test_strips_trailing_space(self):
        # Issue #59: CSVs exportados de Excel costumam trazer espaço sobrando.
        assert clean_cnj("00033258820148010001 ") == "00033258820148010001"

    def test_strips_leading_space(self):
        assert clean_cnj(" 00033258820148010001") == "00033258820148010001"

    def test_removes_newlines_and_tabs(self):
        assert clean_cnj("00033258820148010001\n") == "00033258820148010001"
        assert clean_cnj("\t00033258820148010001\t") == "00033258820148010001"

    def test_removes_internal_whitespace(self):
        assert clean_cnj("0003325 8820148010001") == "00033258820148010001"

    def test_formatted_with_trailing_space(self):
        assert clean_cnj("0003325-88.2014.8.01.0001\n") == "00033258820148010001"


class TestSplitCnj:
    def test_split_clean_number(self):
        partes = split_cnj("00033258820148010001")
        assert partes == {
            "num": "0003325",
            "dv": "88",
            "ano": "2014",
            "justica": "8",
            "tribunal": "01",
            "orgao": "0001",
        }

    def test_split_handles_whitespace(self):
        # Antes da correção #59 isso levantava ValueError silenciosamente
        # quando vindo de DataJud — agora funciona.
        assert split_cnj("00033258820148010001 ")["tribunal"] == "01"

    def test_split_invalid_length_raises(self):
        with pytest.raises(ValueError, match="20 dígitos"):
            split_cnj("123")


class TestFormatCnj:
    def test_format_from_clean(self):
        assert format_cnj("00033258820148010001") == "0003325-88.2014.8.01.0001"

    def test_format_idempotent(self):
        assert format_cnj("0003325-88.2014.8.01.0001") == "0003325-88.2014.8.01.0001"

    def test_lenient_returns_non_string_input(self):
        # Valor numérico vindo de JSON volta como veio, como o None e o texto inválido; a assinatura não o prevê.
        numero: Any = 33258820148010001
        assert format_cnj(numero, strict=False) is numero

    def test_strict_default_raises_on_invalid(self):
        with pytest.raises(ValueError, match="20 dígitos"):
            format_cnj("abc")

    def test_lenient_returns_input_when_invalid(self):
        # refs #201: TJRN/TJRO/TJRR podem receber número parcial do backend.
        assert format_cnj("abc", strict=False) == "abc"
        assert format_cnj("123", strict=False) == "123"

    def test_lenient_passes_none(self):
        assert format_cnj(None, strict=False) is None

    def test_lenient_passes_empty_string(self):
        assert format_cnj("", strict=False) == ""

    def test_lenient_formats_valid_number(self):
        # Caminho feliz com strict=False ainda formata.
        assert format_cnj("00033258820148010001", strict=False) == "0003325-88.2014.8.01.0001"


class TestCnjFormatadoRe:
    def test_acha_cnj_formatado_no_meio_do_texto(self):
        match = CNJ_FORMATADO_RE.search("Apelação Cível (0003325-88.2014.8.01.0001) - Digital")
        assert match is not None
        assert match.group(0) == "0003325-88.2014.8.01.0001"

    def test_ignora_numero_sem_mascara(self):
        assert CNJ_FORMATADO_RE.search("00033258820148010001") is None


@pytest.mark.parametrize(
    ("numero", "esperado"),
    [
        ("00033258820148010001", "0003325-88.2014.8.01.0001"),
        ("0003325-88.2014.8.01.0001", "0003325-88.2014.8.01.0001"),
        # A entrada inválida sai como veio, sem máscara: com letra, curta, vazia ou fora de texto.
        ("0003325-88.2014.8.01.0001x", "0003325-88.2014.8.01.0001x"),
        ("123", "123"),
        ("", ""),
        (None, None),
        (123, 123),
    ],
)
def test_cnj_formatado_poe_a_mascara_so_no_numero_valido(numero, esperado):
    assert cnj_formatado(numero) == esperado


@pytest.mark.parametrize(
    ("numero", "tribunal"),
    [
        ("1000149-71.2024.8.26.0346", "TJSP"),
        ("10001497120248260346", "TJSP"),
        (" 1000149-71.2024.8.26.0346\n", "TJSP"),
        ("0000000-00.2024.8.07.0001", "TJDFT"),
        ("0000000-00.2024.8.12.0001", "TJMS"),
        ("0000000-00.2024.8.13.0001", "TJMG"),
        ("0800123-45.2023.4.05.8300", "TRF5"),
        ("0000000-00.2024.4.06.3801", "TRF6"),
        ("0000000-00.2024.5.02.0001", "TRT2"),
        ("0000000-00.2024.5.00.0000", "TST"),
        ("0000000-00.2024.6.07.0001", "TRE-DF"),
        ("0000000-00.2024.7.05.0001", "STM"),
        ("0000000-00.2024.9.26.0001", "TJMSP"),
        ("0000000-00.2024.1.00.0000", "STF"),
    ],
)
def test_tribunal_do_cnj_pelo_segmento_e_tribunal(numero, tribunal):
    assert tribunal_do_cnj(numero) == tribunal


@pytest.mark.parametrize(
    "numero",
    [
        "0000000-00.2024.8.28.0001",  # não há 28º tribunal estadual
        "0000000-00.2024.4.07.0001",  # nem 7ª região federal
        "0000000-00.2024.0.00.0000",  # segmento 0
        "0000000-00.2024.8.26.000",  # 19 dígitos
        "1000149-71.2024.8.26.0346x",
        None,
        float("nan"),
        20240826,
    ],
)
def test_tribunal_do_cnj_none_no_numero_que_nao_e_de_tribunal(numero):
    assert tribunal_do_cnj(numero) is None


def test_tribunal_do_segmento_tem_todos_os_tribunais_estaduais_e_eleitorais():
    estaduais = {sigla for (segmento, _), sigla in TRIBUNAL_DO_SEGMENTO.items() if segmento == "8"}
    eleitorais = {
        sigla for (segmento, codigo), sigla in TRIBUNAL_DO_SEGMENTO.items() if segmento == "6" and codigo != "00"
    }
    assert len(estaduais) == len(eleitorais) == 27
    assert {"TJDFT", "TJSP", "TJTO"} <= estaduais
    assert {"TRE-DF", "TRE-SP", "TRE-TO"} <= eleitorais


@pytest.mark.parametrize(("numero", "esperado"), [
    ("1045907-05.2026.4.01.0000", True),  # agravo de instrumento, dado no tribunal
    ("00159878620268179000", True),  # turma recursal
    ("1008828-35.2021.4.01.3502", False),
])
def test_comecou_no_tribunal(numero, esperado):
    assert comecou_no_tribunal(numero) is esperado
