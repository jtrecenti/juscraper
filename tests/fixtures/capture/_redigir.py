"""Tira do sample o dado pessoal que não é nome: os números de CPF e de OAB, o e-mail e o PDF de processo.

Os nomes ficam: os samples são de decisões e processos públicos (decisão de 26/12/2026, que tirou a troca de nomes
por fictícios). ``dump`` passa todo sample por :func:`redigir`, sem conferência depois: nenhum teste varre os samples.
Os campos de contato do PDPJ (e-mail, telefone, endereço) saem no próprio ``jusbr.py``, que lê o JSON.
"""
from __future__ import annotations

import re
from fnmatch import fnmatch
from pathlib import Path

_UF = rb"AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO"
# CPF com a pontuação; a máscara de formulário ("999.999.999-99") fica.
_CPF = re.compile(rb"(?<![\w.])\d{3}\.\d{3}\.\d{3}-\d{2}(?!\w)")
# CPF sem pontuação depois do rótulo: "CPF nº 41106890230", "CPF/MF: 41106890230".
_CPF_SOLTO = re.compile(rb"(\bcpf(?:\\?/mf)?[\s:.\-]*(?:n[^\d\s]{0,8}\s*)?)(\d{11})\b", re.I)
# Inscrição na OAB com o rótulo ("OAB/SP 123.456", "OAB: MG 12345", "OAB SP-123456") ou entre parênteses depois do
# nome ("FULANA (RS - 123456)", "Dra. FULANA (12345/SC)").
_OAB = re.compile(rb"(\bOAB[\s:/\-]*(?:(?:" + _UF + rb")[\s:/\-]*)?(?:n[^\d\s]{0,8}\s*)?)(\d[\d.]{2,})")
# O traço em ASCII, em UTF-8 (en e em dash) e em entidade HTML.
_TRACO = rb"(?:-|\xe2\x80[\x93\x94]|&[nm]dash;|&#821[12];)"
_OAB_ENTRE_PARENTESES = re.compile(rb"(\(\s*(?:" + _UF + rb")\s*" + _TRACO + rb"\s*)(\d[\d.]{2,})(?=-?[A-Z]?\s*\))")
# O STF junta as inscrições do mesmo advogado e varia o formato: "FULANO (40645/BA, 01503/A/DF, DF024774/)".
_OAB_NUMERO_E_UF = re.compile(
    rb"([(,]\s*(?:" + _UF + rb"|[A-Z])?)(\d[\d.]{2,})(?=[- ]?[A-Z]?/(?:[A-Z]/)?(?:" + _UF + rb")?/?\s*[,)])"
)
_EMAIL = re.compile(rb"(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.-]*\w")
# PDFs de peça, de sentença e de inteiro teor, que viram o fictício. O do TSE vem num envelope multipart, que fica.
PDFS_DE_PROCESSO = (
    "tests/trf[0-9]/samples/cpopg_pecas/*.pdf",
    "tests/tjms/samples/sentenca/*.pdf",
    "tests/stm/samples/inteiro_teor/*.pdf",
    "tests/tjgo/samples/inteiro_teor/*.pdf",
    "tests/tjmg/samples/inteiro_teor/*.pdf",
    "tests/tjrj/samples/inteiro_teor/*.pdf",
    "tests/tse/samples/inteiro_teor/*.bin",
)
MARCA_DO_PDF_FICTICIO = b"Documento ficticio"


def _zerar(achado: re.Match[bytes]) -> bytes:
    return achado.group(1) + re.sub(rb"\d", b"0", achado.group(2))


def _zerar_cpf(achado: re.Match[bytes]) -> bytes:
    cpf = achado.group(0)
    return cpf if set(cpf) <= set(b"9.-") else re.sub(rb"\d", b"0", cpf)


def redigir(caminho: Path, conteudo: bytes) -> bytes:
    """``conteudo`` sem os números de CPF e de OAB, sem e-mail e, no PDF de processo, com o PDF fictício."""
    if any(fnmatch(caminho.as_posix(), f"*{padrao}") for padrao in PDFS_DE_PROCESSO):
        return trocar_pdf(conteudo)
    if b"%PDF-" in conteudo[:1024] or b"\x00" in conteudo[:2048]:
        return conteudo  # binário: trocar dígitos corromperia o arquivo
    conteudo = _CPF.sub(_zerar_cpf, conteudo)
    for padrao in (_CPF_SOLTO, _OAB, _OAB_ENTRE_PARENTESES, _OAB_NUMERO_E_UF):
        conteudo = padrao.sub(_zerar, conteudo)
    return _EMAIL.sub(b"email@redigido.invalid", conteudo)


def trocar_pdf(conteudo: bytes) -> bytes:
    """``conteudo`` com o PDF de dentro (do ``%PDF-`` ao último ``%%EOF``) trocado pelo :func:`pdf_ficticio`."""
    if MARCA_DO_PDF_FICTICIO in conteudo:
        return conteudo
    inicio = max(conteudo.find(b"%PDF-"), 0)
    fim = conteudo.rfind(b"%%EOF")
    if fim >= inicio:
        fim += len(b"%%EOF")
        fim += next((len(quebra) for quebra in (b"\r\n", b"\n") if conteudo.startswith(quebra, fim)), 0)
    else:  # PDF truncado: vai até a fronteira do envelope, se houver
        fronteira = conteudo.find(b"\r\n--", inicio)
        fim = fronteira if fronteira >= 0 else len(conteudo)
    return conteudo[:inicio] + pdf_ficticio(conteudo[inicio:fim]) + conteudo[fim:]


def pdf_ficticio(original: bytes) -> bytes:
    """PDF de uma página com um aviso e o cabeçalho do ``original`` (``%PDF-1.4`` e a linha binária)."""
    cabecalho = re.match(rb"%PDF-[^\r\n]*[\r\n]+(?:%[^\r\n]*[\r\n]+)?", original)
    texto = MARCA_DO_PDF_FICTICIO + b": o original saiu do sample."
    conteudo = b"BT /F1 12 Tf 72 720 Td (" + texto + b") Tj ET"
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
            b" /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        b"<< /Length %d >>\nstream\n" % len(conteudo) + conteudo + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = bytearray(original[: cabecalho.end()] if cabecalho else b"%PDF-1.4\n")
    posicoes = []
    for numero, objeto in enumerate(objetos, start=1):
        posicoes.append(len(pdf))
        pdf += b"%d 0 obj\n" % numero + objeto + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % posicao for posicao in posicoes)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, xref)
    return bytes(pdf)
