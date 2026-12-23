"""O portal simulado das peças do STF, para os contratos de ``listar_pecas`` e ``baixar_pecas``."""

from __future__ import annotations

import responses
from responses.matchers import query_param_matcher

from juscraper.courts.stf.pecas import BUSCA_POR_NUMERO_URL, VISUALIZADOR_URL
from tests._helpers import load_sample_bytes

PDF = b"%PDF-1.4\n%\xc7\xec\x8f\xa2\n1 0 obj\nendobj\n%%EOF\n"
INCIDENTE = "2224694"  # ADI 3220
INCIDENTE_INEXISTENTE = "999999999"


def url_da_peca(id_peca: str, incidente: str = INCIDENTE) -> str:
    return f"https://redir.stf.jus.br/paginadorpub/paginador.jsp?docTP=TP&docID={id_peca}&prcID={incidente}"


def registrar_autos(incidente: str = INCIDENTE, sample: str = "adi_3220.html") -> None:
    responses.add(
        responses.GET, VISUALIZADOR_URL, body=load_sample_bytes("stf", f"listar_pecas/{sample}"),
        content_type="text/html;charset=windows-1252",
        match=[query_param_matcher({"seqobjetoincidente": incidente})],
    )


def registrar_busca(classe: str, numero: str, **resposta) -> None:
    responses.add(
        responses.GET, BUSCA_POR_NUMERO_URL,
        match=[query_param_matcher({"classe": classe, "numeroProcesso": numero})], **resposta,
    )


def registrar_peca(id_peca: str, **resposta) -> None:
    responses.add(
        responses.GET, url_da_peca(id_peca), **(resposta or {"body": PDF, "content_type": "application/pdf"})
    )


def registrar_desafio(url: str) -> None:
    """O 202 com que o AWS WAF responde sem o cookie, medido em 23/12/2026."""
    responses.add(responses.GET, url, status=202, headers={"x-amzn-waf-action": "challenge"}, content_type="text/html")
