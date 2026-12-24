"""Testes para utilitários de número CNJ."""
from typing import Any

import pytest

from juscraper.common.cnj import CNJ_FORMATADO_RE, clean_cnj, cnj_formatado, format_cnj, split_cnj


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
