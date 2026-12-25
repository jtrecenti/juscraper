"""cposg do TJMG conferido linha a linha contra os samples reais.

O teste de mutação mostrou que trocar o id da secretaria, o rótulo do
assunto, o ``segredo_justica`` por ``None`` ou o número TJMG do cabeçalho
pelo do link passava. Aqui as linhas são comparadas com os valores literais
dos samples; as variações (sem o cabeçalho "NÚMERO TJMG") são recortes deles.
"""
from __future__ import annotations

from datetime import date

from juscraper.courts.tjmg.cposg_parse import cposg_parse, parse_resultado
from tests._helpers import load_sample, trocar


def _html(nome: str) -> str:
    return load_sample("tjmg", f"cposg/{nome}.html", encoding="iso-8859-1")


def test_cposg_parse_linha_inteira_do_sample():
    raw = [
        {
            "id_cnj": "00003597920208130205",
            "resultado": _html("resultado_single"),
            "partes": {"10000264083767001": _html("partes_single")},
            "motivo_falha": None,
            "motivo_falha_partes": {},
        }
    ]

    linhas = cposg_parse(raw).to_dict(orient="records")

    assert linhas == [
        {
            "id_cnj": "00003597920208130205",
            "processo": "0000359-79.2020.8.13.0205",
            "processo_interno": "1.0000.26.408376-7/001",
            "segredo_justica": False,
            "situacao": "ATIVO",
            "secretaria": "Cartório da 3ª Câmara Criminal - Afonso Pena 1500",
            "classe": "Apelação Criminal",
            "assunto": "Lesão Cometida em Razão da Condição de Mulher < Lesão Corporal < DIREITO PENAL",
            "orgao_julgador": "3ª CÂMARA CRIMINAL",
            "data_cadastramento": date(2026, 6, 7),
            "data_distribuicao": date(2026, 6, 9),
            "documento_origem": "00003597920208130205",
            "tipo_documento_origem": "Petição inicial",
            "principal": False,
            "partes": [
                {
                    "tipo": "Apelante",
                    "nome": "Parte Ficticia 3",
                    "baixa": None,
                    "advogados": [{"oab": "000000N/MG", "nome": "Advogado Ficticio 12"}],
                },
                {"tipo": "Apelado", "nome": "MINISTÉRIO PÚBLICO - MPMG", "baixa": None, "advogados": []},
                {"tipo": "Vítima", "nome": "M.F.S.", "baixa": None, "advogados": []},
            ],
            "motivo_falha": None,
        }
    ]


def test_parse_resultado_baixado_sem_cabecalho_numero_tjmg():
    """``resultado_baixado`` não traz "NÚMERO TJMG": o número interno sai do link de partes."""
    assert parse_resultado(_html("resultado_baixado")) == [
        {
            "processo": "0204530-80.2010.8.13.0000",
            "processo_interno": "1.0439.10.003705-0/001",
            "segredo_justica": False,
            "situacao": "BAIXADO",
            "secretaria": "Cartório da 4ª Câmara Cível - Pça Milton Campos",
            "classe": "Agravo de Instrumento-Cv",
            "assunto": "Antecipação de Tutela / Tutela Específica < Processo e Procedimento < "
            "DIREITO PROCESSUAL CIVIL E DO TRABALHO",
            "orgao_julgador": "4ª CÂMARA CÍVEL",
            "data_cadastramento": "28/04/2010",
            "data_distribuicao": "28/04/2010",
            "documento_origem": "043910003705-0",
            "tipo_documento_origem": "Petição inicial",
            "principal": False,
            "_partes_id": "10439100037050001",
        },
        {
            "processo": "0037050-21.2010.8.13.0439",
            "processo_interno": "1.0439.10.003705-0/002",
            "segredo_justica": False,
            "situacao": "BAIXADO",
            "secretaria": "Cartório da 4ª Câmara Cível - Pça Milton Campos",
            "classe": "Apelação Cível",
            "assunto": "Tratamento Médico-Hospitalar e/ou Fornecimento de Medicamentos < Saúde < Serviços < "
            "DIREITO ADMINISTRATIVO E OUTRAS MATÉRIAS DE DIREITO PÚBLICO",
            "orgao_julgador": "4ª CÂMARA CÍVEL",
            "data_cadastramento": "25/01/2012",
            "data_distribuicao": "02/02/2012",
            "documento_origem": "043910003705-0",
            "tipo_documento_origem": "PROCESSO",
            "principal": False,
            "_partes_id": "10439100037050002",
        },
    ]


def test_parse_resultado_segredo_tira_o_numero_interno_do_cabecalho():
    """No segredo de justiça não há link de partes: o número interno só vem do cabeçalho "NÚMERO TJMG"."""
    linhas = parse_resultado(_html("resultado_segredo"))

    assert [(linha["processo"], linha["processo_interno"]) for linha in linhas] == [
        ("5005546-42.2023.8.13.0701", "1.0000.24.221223-1/003"),
        ("5005546-42.2023.8.13.0701", "1.0000.24.221223-1/004"),
        ("2212249-88.2024.8.13.0000", "1.0000.24.221223-1/001"),
        ("2212249-88.2024.8.13.0000", "1.0000.24.221223-1/002"),
    ]
    assert all(linha["segredo_justica"] is True for linha in linhas)


def test_parse_resultado_segredo_sem_cabecalho_fica_sem_numero_interno():
    """Recorte do sample sem o cabeçalho: sem ele e sem o link, ``processo_interno`` é ``None``."""
    html = load_sample("tjmg", "cposg/resultado_segredo.html", encoding="iso-8859-1")
    html = trocar(html, "MERO TJMG:", "MERO XXXX:", vezes=4)

    assert [linha["processo_interno"] for linha in parse_resultado(html)] == [None] * 4


def test_parse_resultado_numero_interno_pelo_link_quando_falta_o_cabecalho():
    """Recorte do ``resultado_multi`` sem o cabeçalho: o número sai formatado do link (17 dígitos)."""
    html = trocar(_html("resultado_multi"), "MERO TJMG:", "MERO XXXX:", vezes=2)

    assert [linha["processo_interno"] for linha in parse_resultado(html)] == [
        "1.0000.26.149284-7/001",
        "1.0000.26.149284-7/002",
    ]
