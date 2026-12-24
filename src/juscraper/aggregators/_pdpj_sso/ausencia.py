"""Leitura do 404 e do 400 com que as APIs da PDPJ dizem que não há registro ou que o id pedido não serve."""

import requests

from ...core.corpo_json import corpo_json_objeto
from ...core.failures import status_http

_MENSAGEM_SEM_REGISTRO = "encontrados registros"
"""Trecho da ``message`` do 404 da ``pesquisa`` do PDPJ e dos documentos do JusBR, "Não foram encontrados registros"."""

_MENSAGEM_ID_INVALIDO = "id do documento inválido"
"""Trecho da ``message`` do 400 dos documentos do JusBR, "Filtro Id do Documento inválido"."""


def e_sem_registro(exc: BaseException) -> bool:
    """Exige a mensagem de ausência para não confundir um 404 de roteamento com o que não existe."""
    return _resposta_diz(exc, 404, _MENSAGEM_SEM_REGISTRO)


def e_id_de_documento_invalido(exc: BaseException) -> bool:
    """Exige a mensagem do id fora do formato: outro 400 pode ser defeito do pedido, e não da entrada."""
    return _resposta_diz(exc, 400, _MENSAGEM_ID_INVALIDO)


def _resposta_diz(exc: BaseException, status: int, trecho: str) -> bool:
    # O ``isinstance`` e o ``None``, que ``status_http`` já exclui, só estreitam o tipo para o mypy.
    if status_http(exc) != status or not isinstance(exc, requests.HTTPError) or exc.response is None:
        return False
    mensagem = corpo_json_objeto(exc.response).get("message")
    return isinstance(mensagem, str) and trecho in mensagem.lower()
