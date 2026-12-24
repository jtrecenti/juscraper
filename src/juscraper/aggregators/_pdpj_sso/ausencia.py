"""Leitura do 404 e do 400 com que as APIs da PDPJ dizem que não há registro ou que o id pedido não serve."""

import requests

from ...core.corpo_json import corpo_json_objeto
from ...core.failures import MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, motivo_do_item, status_http

SINAL_DOCUMENTO_NAO_ENCONTRADO = "a API respondeu 404 com a mensagem de que não há registro do documento"
"""Sinal do ``nao_encontrado`` no aviso do ``download_documents`` do JusBR e do PDPJ."""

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


def motivo_do_documento(exc: BaseException) -> str:
    """O motivo da falha no texto ou no binário, com os dois definitivos que a API declara no corpo.

    Em 24/12/2026 (#1030), no JusBR e num processo real, o ``idDocumento`` inexistente deu 404 com "Não foram
    encontrados registros" (``nao_encontrado``), e o fora do formato, 400 com "Filtro Id do Documento inválido"
    (``entrada_invalida``). Sem essas mensagens, saem ``http_404`` e ``http_400``, inclusive o 404 de "Processo
    informado não existe no ambiente consultado.", que no JusBR contradiz a listagem de onde o processo veio.
    O host do PDPJ não foi medido (#1393): se o corpo dele for outro, nada muda ali. A falha que interrompe o
    lote sobe, como em :func:`~juscraper.core.failures.motivo_do_item`.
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
