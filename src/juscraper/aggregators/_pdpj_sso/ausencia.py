"""Leitura do 404 com que as APIs da PDPJ dizem que não há registro."""

import requests

from ...core.corpo_json import corpo_json_objeto
from ...core.failures import status_http

_MENSAGEM_SEM_REGISTRO = "encontrados registros"
"""Trecho da ``message`` do 404 da ``pesquisa`` do PDPJ e dos documentos do JusBR, "Não foram encontrados registros"."""


def e_sem_registro(exc: BaseException) -> bool:
    """Exige a mensagem de ausência para não confundir um 404 de roteamento com o que não existe."""
    # O ``isinstance`` e o ``None``, que ``status_http`` já exclui, só estreitam o tipo para o mypy.
    if status_http(exc) != 404 or not isinstance(exc, requests.HTTPError) or exc.response is None:
        return False
    mensagem = corpo_json_objeto(exc.response).get("message")
    return isinstance(mensagem, str) and _MENSAGEM_SEM_REGISTRO in mensagem.lower()
