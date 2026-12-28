"""O portal de processos do STF simulado, para os contratos de ``consultar_processos``."""

from __future__ import annotations

import responses
from responses.matchers import query_param_matcher

from juscraper.courts.stf.processos import CABECALHO_URL, ENDERECO_DA_ABA
from juscraper.courts.stf.processos_schemas import ABAS
from tests._helpers import load_sample, load_sample_bytes

INCIDENTE = "1480210"  # ADI 4
SIGILOSO = "5651823"  # Inq 4781
INEXISTENTE = "999999999"
ENDERECOS = {"cabecalho": CABECALHO_URL, **ENDERECO_DA_ABA}


def pagina(processo: str, nome: str) -> str:
    return load_sample("stf", f"consultar_processos/{processo}_{nome}.html")


def registrar_pagina(nome: str, incidente: str = INCIDENTE, **resposta) -> None:
    """A página ``nome`` (``cabecalho`` ou uma aba) do ``incidente``, sem charset no cabeçalho, como no portal."""
    responses.add(
        responses.GET, ENDERECOS[nome], content_type="text/html",
        match=[query_param_matcher({"incidente": incidente})], **resposta,
    )


def registrar_adi_4(incidente: str = INCIDENTE) -> None:
    for nome in ("cabecalho", *ABAS):
        registrar_pagina(nome, incidente, body=load_sample_bytes("stf", f"consultar_processos/adi_4_{nome}.html"))
