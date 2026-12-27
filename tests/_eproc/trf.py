"""O portal falso do eproc do TRF2 e do TRF4, com os samples de ``tests/<sigla>/samples/``."""
from __future__ import annotations

from typing import Any

import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher

from juscraper import _classe
from juscraper.courts._eproc.busca import endereco, endereco_da_pagina
from tests._helpers import load_sample_bytes

SIGLAS = ("trf2", "trf4")
TIPO_HTML = "text/html; charset=iso-8859-1"


def controlador(sigla: str) -> str:
    """O ``externo_controlador.php`` do tribunal."""
    classe: Any = _classe(sigla)
    endereco_do_portal: str = classe.CONTROLADOR
    return endereco_do_portal


def url_da_pagina(sigla: str, pagina: int) -> str:
    return endereco_da_pagina(controlador(sigla), pagina)


def adicionar_pagina(sigla: str, pesquisa: str, pagina: int, sample: str) -> None:
    """A página 1 vai ao formulário, e as seguintes, ao AJAX; o corpo confere o termo e a página."""
    responses.add(
        responses.POST,
        url_da_pagina(sigla, pagina),
        body=load_sample_bytes(sigla, sample),
        content_type=TIPO_HTML,
        match=[urlencoded_params_matcher(
            {"txtPesquisa": pesquisa, "hdnPaginaAtual": str(pagina)}, strict_match=False, allow_blank=True,
        )],
    )


def url_das_listas(sigla: str) -> str:
    return endereco(controlador(sigla), "ajax_carregar_listas_pesquisa")


def adicionar_listas(sigla: str) -> responses.BaseResponse:
    """As opções de classe, relator e órgão julgador do formulário."""
    return responses.add(responses.POST, url_das_listas(sigla), body=load_sample_bytes(sigla, "cjsg/listas.json"))


def adicionar_documento(sigla: str, id_jurisprudencia: str, corpo: bytes) -> None:
    """A resposta do inteiro teor."""
    responses.add(
        responses.GET,
        controlador(sigla),
        body=corpo,
        content_type=TIPO_HTML,
        match=[query_param_matcher(
            {"acao": "jurisprudencia@jurisprudencia/download_inteiro_teor", "id_jurisprudencia": id_jurisprudencia}
        )],
    )
