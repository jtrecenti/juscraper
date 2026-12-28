"""O ``dump`` da captura tira do sample o CPF, a OAB, o e-mail e o PDF de processo, e deixa os nomes."""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.fixtures.capture._redigir import MARCA_DO_PDF_FICTICIO, redigir
from tests.fixtures.capture.jusbr import _neutralizar

HTML = Path("tests/tjxx/samples/cjsg/pagina.html")


@pytest.mark.parametrize(
    ("texto", "redigido"),
    [
        ("Joana Exemplar Teixeira, CPF 123.456.789-09", "Joana Exemplar Teixeira, CPF 000.000.000-00"),
        ("CPF nº 12345678909.", "CPF nº 00000000000."),
        ("CPF/MF: 12345678909", "CPF/MF: 00000000000"),
        ("Rui Preto Moreira (OAB/SP 123.456)", "Rui Preto Moreira (OAB/SP 000.000)"),
        ("OAB: MG 12345", "OAB: MG 00000"),
        ("RUI PRETO MOREIRA (RS - 123456)", "RUI PRETO MOREIRA (RS - 000000)"),
        ("RUI PRETO MOREIRA (RJ – 123456-A)", "RUI PRETO MOREIRA (RJ – 000000-A)"),
        ("Dra. Joana Teixeira (12345/SC)", "Dra. Joana Teixeira (00000/SC)"),
        ("RUI PRETO (40645/BA, 0031546/DF, 123-A/SP)", "RUI PRETO (00000/BA, 0000000/DF, 000-A/SP)"),
        ("RUI PRETO (01503/A/DF, A1656/AM, 172.515/SP/)", "RUI PRETO (00000/A/DF, A0000/AM, 000.000/SP/)"),
        ("RUI PRETO (DF024774/)", "RUI PRETO (DF000000/)"),
        ("escreva a joana.teixeira@exemplo.com.br", "escreva a email@redigido.invalid"),
        # A máscara do formulário e o número de processo ficam.
        ("Formato: 999.999.999-99", "Formato: 999.999.999-99"),
        ("Processo 0001234-56.2024.8.26.0100", "Processo 0001234-56.2024.8.26.0100"),
    ],
)
def test_zera_cpf_e_oab_e_troca_o_email(texto: str, redigido: str) -> None:
    assert redigir(HTML, texto.encode()).decode() == redigido


def test_pdf_de_processo_vira_o_ficticio_com_o_cabecalho_do_original() -> None:
    original = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n(Joana Exemplar Teixeira)\nendobj\n%%EOF\n"

    pdf = redigir(Path("tests/trf1/samples/cpopg_pecas/documento.pdf"), original)

    assert pdf.startswith(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    assert MARCA_DO_PDF_FICTICIO in pdf
    assert b"Joana" not in pdf


def test_binario_fora_dos_pdfs_de_processo_fica_como_veio() -> None:
    binario = b"\x89PNG\r\n\x1a\n\x00\x00CPF 123.456.789-09"
    assert redigir(Path("tests/tjxx/samples/x/imagem.png"), binario) == binario


def test_pdpj_perde_os_campos_de_contato_e_o_numero_do_cpf_e_fica_com_o_nome() -> None:
    parte = {
        "nome": "Joana Exemplar Teixeira",
        "email": "joana@exemplo.com",
        "endereco": {"logradouro": "Rua Exemplo, 1"},
        "nomeMae": "Ana Exemplar",
        "cadastroReceitaFederal": [{"numero": 12345678909, "tipo": "CPF"}],
        "tipoParte": "AUTOR",
    }

    assert _neutralizar(parte, {}) == {
        "nome": "Joana Exemplar Teixeira",
        "email": "REDACTED",
        "endereco": "REDACTED",
        "nomeMae": "REDACTED",
        "cadastroReceitaFederal": [{"numero": 0, "tipo": "CPF"}],
        "tipoParte": "AUTOR",
    }
