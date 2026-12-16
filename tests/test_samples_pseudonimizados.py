"""Guarda dos dados pessoais nos samples: nenhum nome real de pessoa física volta.

A regra está em ``CONTRIBUTING.md`` > **Tests** > **Dados pessoais nos
samples**; o helper que pseudonimiza é ``tests/fixtures/capture/_pseudonimizar.py``.
Os samples das famílias de consulta processual passam por ele de novo sem
mudar nada; o CPF completo e o PDF de processo não voltam a nenhum sample.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from juscraper.core.download import tem_cabecalho_pdf
from tests.fixtures.capture._pseudonimizar import (
    FAMILIAS,
    MARCA_DO_PDF_FICTICIO,
    PDFS_DE_PROCESSO,
    Pseudonimizador,
    _casa,
    familias_de,
    fica_no_sample,
    nomes_reais,
    pdf_ficticio,
    pseudonimizar_lote,
    zerar_documentos,
)

TESTS = Path(__file__).parent
SAMPLES = sorted(caminho for caminho in TESTS.glob("*/samples/**/*") if caminho.is_file())
COBERTOS = [caminho for caminho in SAMPLES if familias_de(caminho)]
PDFS = [caminho for caminho in SAMPLES if _casa(caminho, PDFS_DE_PROCESSO)]

# CPF completo (11 dígitos), fora as máscaras e os já zerados.
CPF_COMPLETO = re.compile(rb"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
# Pendente: os samples de jurisprudência ainda não passam pelo helper
# (CONTRIBUTING.md > Dados pessoais nos samples > Pendente). A lista só
# encolhe: sample novo com CPF reprova.
CPF_EM_JURISPRUDENCIA = {
    "tjms/samples/cjpg/single_page.html",
    "tjmt/samples/cjsg/filtro_classe.json",
    "tjsp/samples/cjpg/results_normal_page_01.html",
    "tjto/samples/cjpg/sentencas_page_01.html",
}

NOME_REAL = "Joana Exemplar Teixeira"


def _id(caminho: Path) -> str:
    return caminho.relative_to(TESTS).as_posix()


@pytest.mark.parametrize("familia", FAMILIAS, ids=lambda familia: familia.nome)
def test_cada_familia_cobre_samples(familia) -> None:
    """O padrão de caminho de uma família que não casa com nada deixaria os samples dela sem guarda."""
    assert any(familia.cobre(caminho) for caminho in SAMPLES)


@pytest.mark.parametrize("caminho", COBERTOS, ids=_id)
def test_sample_de_consulta_processual_esta_pseudonimizado(caminho: Path) -> None:
    conteudo = caminho.read_bytes()
    assert nomes_reais(caminho, conteudo) == []
    # Passar de novo pelo helper não muda nada: CPF e OAB zerados, texto livre cortado.
    assert pseudonimizar_lote({caminho: conteudo})[caminho] == conteudo, (
        f"rode: python -m tests.fixtures.capture._pseudonimizar {_id(caminho)}"
    )


def test_nenhum_sample_traz_cpf_completo() -> None:
    com_cpf = set()
    for caminho in SAMPLES:
        cpfs = {cpf for cpf in CPF_COMPLETO.findall(caminho.read_bytes()) if set(cpf) - set(b"0.-") - set(b"9")}
        if cpfs:
            com_cpf.add(_id(caminho))
    assert com_cpf <= CPF_EM_JURISPRUDENCIA, sorted(com_cpf - CPF_EM_JURISPRUDENCIA)
    assert com_cpf >= CPF_EM_JURISPRUDENCIA, "tire de CPF_EM_JURISPRUDENCIA o sample que já não traz CPF"


@pytest.mark.parametrize("caminho", PDFS, ids=_id)
def test_pdf_de_processo_e_o_ficticio(caminho: Path) -> None:
    conteudo = caminho.read_bytes()
    assert MARCA_DO_PDF_FICTICIO in conteudo
    assert tem_cabecalho_pdf(conteudo)


# O único módulo que grava o arquivo: o próprio helper.
GRAVAM_DIRETO = {"_pseudonimizar.py"}
ESCRITA_DIRETA = re.compile(r"\.write_(?:bytes|text)\(|\bopen\([^)]*['\"][wa]b?['\"]")


def test_scripts_de_captura_gravam_pelo_dump() -> None:
    """Sample gravado fora do ``dump`` não passa pelo helper."""
    capture = TESTS / "fixtures" / "capture"
    diretos = [
        f"{script.name}:{numero}"
        for script in sorted(capture.glob("*.py"))
        if script.name not in GRAVAM_DIRETO
        for numero, linha in enumerate(script.read_text(encoding="utf-8").splitlines(), start=1)
        if ESCRITA_DIRETA.search(linha)
    ]
    assert diretos == []


def _sample_com_ficticio(familia) -> tuple[Path, bytes, str]:
    for caminho in COBERTOS:
        if familia.cobre(caminho):
            conteudo = caminho.read_bytes()
            for ficticio in ("Parte Ficticia 1", "Advogado Ficticio 1"):
                if ficticio.encode() in conteudo:
                    return caminho, conteudo, ficticio
    pytest.fail(f"nenhum sample da família {familia.nome} traz um nome fictício")


@pytest.mark.parametrize("familia", FAMILIAS, ids=lambda familia: familia.nome)
def test_nome_real_de_volta_reprova(familia) -> None:
    """A guarda acima reprova o sample em que um nome real volta ao campo da parte."""
    caminho, conteudo, ficticio = _sample_com_ficticio(familia)
    mutado = conteudo.replace(ficticio.encode(), NOME_REAL.encode())

    assert NOME_REAL in nomes_reais(caminho, mutado)
    assert pseudonimizar_lote({caminho: mutado})[caminho] != mutado


def test_troca_o_nome_em_toda_grafia() -> None:
    trocar = Pseudonimizador(["José da Conceição"], ["Maria Antônia Souza"])
    texto = "JOS&Eacute; DA CONCEI&Ccedil;&Atilde;O; Jose da Conceicao; Maria Ant\\u00f4nia Souza (OAB 123456/SP)"

    assert trocar(texto) == "Parte Ficticia 1; Parte Ficticia 1; Advogado Ficticio 1 (OAB 000000/SP)"


def test_sobra_do_nome_trocado_aparece_na_conferencia() -> None:
    trocar = Pseudonimizador(["Otavio Zanetti Quintela"])
    trocado = trocar("Autor: Otavio Zanetti Quintela. Certidão: intimado o Sr. Quintela.")

    assert trocar.sobras(trocado) == ["Quintela"]
    assert trocar.sobras(trocado, ignorar=["Quintela"]) == []


def test_palavra_do_nome_so_e_neutra_dentro_do_trecho_neutro() -> None:
    """A cidade da comarca que repete o sobrenome passa no foro e conta fora dele."""
    trocar = Pseudonimizador(["Rui Preto Moreira"])
    foro = "Foro de São José do Rio Preto"

    assert trocar.sobras(trocar(f"{foro}. Réu: Rui Preto Moreira."), neutros=[foro]) == []
    assert trocar.sobras(trocar(f"{foro}. Intimado o Sr. Preto."), neutros=[foro]) == ["Preto"]
    assert trocar.sobras(trocar("Foro de S&atilde;o Jos&eacute; do Rio Preto"), neutros=[foro]) == []


def test_zera_cpf_e_oab_mas_nao_a_mascara_nem_a_oab_ficticia() -> None:
    texto = "CPF 123.456.789-09, CPF nº 12345678909, OAB/SP 123.456, máscara 999.999.999-99, OAB 000001"

    assert zerar_documentos(texto) == (
        "CPF 000.000.000-00, CPF nº 00000000000, OAB/SP 000.000, máscara 999.999.999-99, OAB 000001"
    )


@pytest.mark.parametrize(
    "nome",
    [
        "Fazenda Pública do Estado de São Paulo",
        "Ministério Público do Estado de Minas Gerais",
        "Banco do Brasil S/A",
        "Parte Ficticia 3",
    ],
)
def test_ente_empresa_e_ficticio_ficam(nome: str) -> None:
    assert fica_no_sample(nome)


# A firma individual leva o nome do dono e sai como a pessoa.
@pytest.mark.parametrize("nome", ["Joana Exemplar Teixeira", "Joana Exemplar Teixeira ME"])
def test_pessoa_fisica_e_firma_individual_saem(nome: str) -> None:
    assert not fica_no_sample(nome)


def test_pdf_ficticio_guarda_o_cabecalho_do_original() -> None:
    original = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Nome (Joana Exemplar Teixeira) >>\nendobj\n"

    pdf = pdf_ficticio(original)

    assert pdf.startswith(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    assert MARCA_DO_PDF_FICTICIO in pdf
    assert b"Joana" not in pdf
