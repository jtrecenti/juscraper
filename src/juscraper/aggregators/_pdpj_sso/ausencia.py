"""Leitura do 404 e do 400 com que as APIs da PDPJ dizem que não há registro ou que o id pedido não serve."""

import requests

from ...core.corpo_json import corpo_json_objeto
from ...core.failures import MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, motivo_do_item, status_http

_MENSAGEM_SEM_REGISTRO = "encontrados registros"
"""Trecho da ``message`` do 404 da ``pesquisa`` do PDPJ e dos documentos, "Não foram encontrados registros"."""

_MENSAGEM_PROCESSO_INEXISTENTE = "processo informado não existe"
"""Trecho da ``message`` do 404 ao CNJ inexistente, "Processo informado não existe no ambiente consultado.".

A mesma na listagem do JusBR e nos endpoints por processo do PDPJ (@jtrecenti, 24 e 25/12/2026, #1030 e #1393).
"""

_MENSAGEM_ID_INVALIDO = "id do documento inválido"
"""Trecho da ``message`` do 400 dos documentos, "Filtro Id do Documento inválido"."""


def e_sem_registro(exc: BaseException) -> bool:
    """Exige a mensagem de ausência para não confundir um 404 de roteamento com o que não existe."""
    return _resposta_diz(exc, 404, _MENSAGEM_SEM_REGISTRO)


def e_processo_inexistente(exc: BaseException) -> bool:
    """Diz se o 404 nega o processo do pedido, e não o documento; cada raspador decide o que isso significa.

    Como em :func:`e_sem_registro`, o 404 sem a mensagem (o de roteamento, a página de erro do gateway) não conta.
    """
    return _resposta_diz(exc, 404, _MENSAGEM_PROCESSO_INEXISTENTE)


def e_id_de_documento_invalido(exc: BaseException) -> bool:
    """Exige a mensagem do id fora do formato: outro 400 pode ser defeito do pedido, e não da entrada."""
    return _resposta_diz(exc, 400, _MENSAGEM_ID_INVALIDO)


def motivo_do_documento(exc: BaseException) -> str:
    """O motivo da falha no texto ou no binário, com os dois definitivos que a API declara no corpo.

    Medido num processo real, com as mesmas mensagens no JusBR (24/12/2026, #1030) e no PDPJ (25/12/2026, #1393):
    o id de documento inexistente dá 404 com "Não foram encontrados registros" (``nao_encontrado``), e o fora do
    formato, 400 com "Filtro Id do Documento inválido" (``entrada_invalida``). Sem essas mensagens, saem
    ``http_404`` e ``http_400``, inclusive o 404 de :func:`e_processo_inexistente`, que no JusBR contradiz a
    listagem de onde o processo veio; o PDPJ o lê antes, como ausência. A falha que interrompe o lote sobe, como
    em :func:`~juscraper.core.failures.motivo_do_item`.
    """
    motivo = motivo_do_item(exc)
    if e_sem_registro(exc):
        return MOTIVO_NAO_ENCONTRADO
    if e_id_de_documento_invalido(exc):
        return MOTIVO_ENTRADA_INVALIDA
    return motivo


def _resposta_diz(exc: BaseException, status: int, trecho: str) -> bool:
    # O ``isinstance`` e o ``None``, que ``status_http`` já exclui, só estreitam o tipo para o mypy.
    if status_http(exc) != status or not isinstance(exc, requests.HTTPError) or exc.response is None:
        return False
    mensagem = corpo_json_objeto(exc.response).get("message")
    return isinstance(mensagem, str) and trecho in mensagem.lower()
