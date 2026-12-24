"""Funções de download do JusBR.

Os ``fetch_*`` recebem ``request_fn``, em geral o ``_request_with_retry`` do raspador.
Nenhum absorve erro (``HTTPError``, ``RetryExhaustedError``, ``Timeout``,
``ConnectionError``, ``InvalidJSONResponseError`` sobem ao :mod:`client`), exceto o
404 da listagem, que a API usa para CNJ inexistente. O motivo da falha de um
documento sai de :func:`motivo_do_documento`.
"""

import logging
from collections.abc import Callable
from typing import Any

import requests

from ...common.cnj import clean_cnj
from ...common.logging_cfg import redact_headers
from ...core.corpo_json import exigir_json
from ...core.exceptions import InvalidJSONResponseError
from ...core.failures import MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, e_status, motivo_do_item
from .._pdpj_sso.ausencia import e_id_de_documento_invalido, e_sem_registro

logger = logging.getLogger(__name__)


# Type alias: contrato mínimo do callable usado pelos fetch_*. Mesma assinatura
# de ``HTTPScraper._request_with_retry`` (method, url, **kwargs) -> Response.
RequestFn = Callable[..., requests.Response]


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/135.0.0.0 Safari/537.36 Edg/135.0.0.0"
)

# A listagem responde 404 com JSON de erro para CNJ inexistente, nunca 200 com
# ``content`` vazio (``tests/fixtures/capture/README.md``). Nos detalhes, o CNJ
# inexistente responde 401, com o corpo do token inválido (medido em 24/12/2026,
# #1030): o 404 deles nunca foi visto e conta como falha. O 404 dos documentos se
# lê pelo corpo, em ``motivo_do_documento``.
_STATUS_CNJ_INEXISTENTE = 404


def fetch_process_list(
    request_fn: RequestFn,
    cnj_cleaned: str,
    base_api_url: str
) -> dict[str, Any]:
    """Busca a lista de processos que casam com um CNJ.

    Returns:
        O objeto JSON da listagem; para CNJ inexistente (404), ``{"content": []}``.

    Raises:
        InvalidJSONResponseError: Corpo que não é JSON, ou sem a lista ``content`` de objetos.
        requests.HTTPError: Status de erro diferente de 404.
    """
    url = f"{base_api_url}?numeroProcesso={cnj_cleaned}"
    logger.debug("Buscando a lista de processos em %s", url)
    try:
        response = request_fn("GET", url, perfil="listagem")
    except requests.HTTPError as exc:
        if e_status(exc, _STATUS_CNJ_INEXISTENTE):
            logger.info("CNJ %s inexistente na listagem (HTTP 404).", cnj_cleaned)
            return {"content": []}
        raise
    data = exigir_json(response, dict, url=url)
    content = data.get("content")
    if not isinstance(content, list) or not all(isinstance(item, dict) for item in content):
        raise InvalidJSONResponseError.fora_da_forma(response, url=url)
    return data


def fetch_process_details(
    request_fn: RequestFn,
    numero_processo_oficial: str,
    base_api_url: str
) -> dict[str, Any] | list[dict[str, Any]]:
    """Busca os detalhes de um processo pelo número oficial: lista com o objeto, ou objeto solto.

    Raises:
        InvalidJSONResponseError: Corpo que não é objeto nem lista com objeto no primeiro item.
    """
    url = f"{base_api_url}{numero_processo_oficial}"
    logger.debug("Buscando os detalhes do processo em %s", url)
    response = request_fn("GET", url, perfil="listagem")
    data = exigir_json(response, url=url)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data
    raise InvalidJSONResponseError.fora_da_forma(response, url=url)


def motivo_do_documento(exc: BaseException) -> str:
    """O motivo da falha no texto ou no binário, com os dois definitivos que a API declara no corpo.

    Em 24/12/2026 (#1030), num processo real, o ``idDocumento`` inexistente deu 404 com "Não foram encontrados
    registros" (``nao_encontrado``), e o fora do formato, 400 com "Filtro Id do Documento inválido"
    (``entrada_invalida``). Sem essas mensagens, saem ``http_404`` e ``http_400``, inclusive o 404 de "Processo
    informado não existe no ambiente consultado.", que contradiz a listagem de onde o processo veio. A falha que
    interrompe o lote sobe, como em :func:`~juscraper.core.failures.motivo_do_item`.
    """
    motivo = motivo_do_item(exc)
    if e_sem_registro(exc):
        return MOTIVO_NAO_ENCONTRADO
    if e_id_de_documento_invalido(exc):
        return MOTIVO_ENTRADA_INVALIDA
    return motivo


def fetch_document_text(
    request_fn: RequestFn,
    numero_processo: str,
    id_documento: str,
    base_api_url_docs: str,
) -> str:
    """Baixa o texto bruto de um documento, em UTF-8 ou no encoding que o ``requests`` detectar."""
    # Recebe o CNJ limpo na URL, mas espera o CNJ original (com máscara) para a query string
    numero_processo_url = clean_cnj(numero_processo)
    numero_processo_param = numero_processo  # original, pode estar com máscara
    doc_url = (
        f"{base_api_url_docs.rstrip('/')}/{numero_processo_url}/documentos/{id_documento}/texto"
        f"?numeroProcesso={numero_processo_param}&idDocumento={id_documento}"
    )

    # O ``Authorization`` não entra aqui: quem o põe em toda requisição é o
    # ``AuthPdpj`` em ``session.auth`` (``_pdpj_sso.renovacao``), que sobrescreve
    # o cabeçalho e renova o token quando ele está para vencer.
    request_headers = {
        'accept': '*/*',
        'user-agent': USER_AGENT,
        'referer': 'https://portaldeservicos.pdpj.jus.br/consulta',
    }

    logger.debug("[JUSBR DEBUG] Baixando documento: URL=%s", doc_url)
    logger.debug("[JUSBR DEBUG] Headers: %s", redact_headers(request_headers))

    response = request_fn("GET", doc_url, headers=request_headers, perfil="documento")
    try:
        content_str: str = response.content.decode('utf-8')
    except UnicodeDecodeError:
        logger.warning(
            "Decodificação UTF-8 falhou no documento %s do processo %s; "
            "usando response.text (encoding detectado: %s).",
            id_documento, numero_processo, response.encoding
        )
        # O requests adivinha o encoding pelos cabeçalhos e pelo corpo.
        fallback: str = response.text
        return fallback
    return content_str


def fetch_document_binary(
    request_fn: RequestFn,
    numero_processo: str,
    id_documento: str,
    base_api_url_docs: str
) -> bytes:
    """Baixa o binário de um documento."""
    numero_processo_param = numero_processo  # original, pode estar com máscara
    doc_url = (
        f"{base_api_url_docs.rstrip('/')}/{numero_processo_param}/documentos/{id_documento}/binario"
    )
    logger.debug("Buscando o binário do documento em %s", doc_url)
    response = request_fn("GET", doc_url, perfil="documento")
    content: bytes = response.content
    return content
