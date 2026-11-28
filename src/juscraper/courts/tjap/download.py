"""Downloads raw results from the TJAP jurisprudence search (Tucujuris)."""
import logging
import time
from types import MappingProxyType
from typing import cast

from tqdm import tqdm

from juscraper.core.http import RequestFn
from juscraper.utils.pagination import ConferenciaDePaginas, PaginaEsperada, exigir_pagina, paginas_unicas

from .exceptions import TJAPApiError, TJAPSecurityCheckError

logger = logging.getLogger(__name__)

BASE_URL = "https://tucujuris.tjap.jus.br/api/publico/consultar-jurisprudencia"
SITE_URL = "https://tucujuris.tjap.jus.br"
FRONT_URL = SITE_URL + "/pages/consultar-jurisprudencia/consultar-jurisprudencia.html"
RESULTS_PER_PAGE = 20

# Mensagem do envelope quando a busca não retorna nada — é um resultado legítimo
# (zero hits), não um erro: deve virar DataFrame vazio, não exceção.
NO_RESULTS_MESSAGE = "Nenhum resultado encontrado."


def _busca_vazia(data: dict) -> bool:
    """Diz se o envelope é o de busca sem resultados (``status`` ``ERRO`` com :data:`NO_RESULTS_MESSAGE`)."""
    return data.get("status") == "ERRO" and (data.get("mensagem") or "").strip() == NO_RESULTS_MESSAGE


def _raise_for_error_envelope(data: dict) -> None:
    """Levanta exceção se a resposta do Tucujuris for um envelope de erro.

    O backend devolve HTTP-200 mesmo em falha, com
    ``{"status": "ERRO", "mensagem": ..., "detalhe": ...}`` e sem a chave
    ``dados``. Sem isso, ``cjsg_download_manager`` interpretaria o erro como "0
    resultados" (ver issue #279). ``"Nenhum resultado encontrado."`` é a única
    mensagem ``ERRO`` que representa sucesso (zero hits) e passa batido.
    """
    if data.get("status") != "ERRO" or _busca_vazia(data):
        return
    mensagem = (data.get("mensagem") or "").strip()
    detalhe = data.get("detalhe")
    if "verificação de segurança" in mensagem.lower():
        raise TJAPSecurityCheckError(mensagem, detalhe)
    raise TJAPApiError(mensagem, detalhe)


def _build_payload(
    pesquisa: str,
    offset: int = 0,
    orgao: str = "0",
    numero_cnj: str | None = None,
    numero_acordao: str | None = None,
    numero_ano: str | None = None,
    palavras_exatas: bool = False,
    relator: str | None = None,
    secretaria: str | None = None,
    classe: str | None = None,
    votacao: str = "0",
    origem: str | None = None,
    tipo_jurisprudencia: str | None = None,
) -> dict:
    """Build the JSON payload for the TJAP search API."""
    payload: dict = {
        "orgao": orgao,
        "ementa": pesquisa,
        "votacao": votacao,
        "tipo_jurisprudencia": tipo_jurisprudencia,
    }

    if offset > 0:
        payload["offset"] = offset
    if numero_cnj:
        payload["numeroCNJ"] = numero_cnj
    if numero_acordao:
        payload["numeroAcordao"] = numero_acordao
    if numero_ano:
        payload["numeroAno"] = numero_ano
    if palavras_exatas:
        payload["palavrasExatas"] = True
    if relator:
        payload["relator"] = relator
    if secretaria:
        payload["secretaria"] = secretaria
    if classe:
        payload["classe"] = classe
    if origem:
        payload["origem"] = origem

    return payload


def _n_itens(data: object) -> int | None:
    """Itens da resposta: ``0`` no envelope de busca vazia, ``None`` se ela não é página de resultados."""
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("dados"), list):
        return len(data["dados"])
    return 0 if _busca_vazia(data) else None


def _ids(data: dict) -> list:
    """O ``id`` de cada item da resposta."""
    return [item.get("id") for item in data.get("dados") or []]


_RESULTADOS = PaginaEsperada(
    "TJAP",
    "cjsg",
    lambda data: _n_itens(data) is not None,
    "a página de resultados (envelope com 'dados')",
    "o portal respondeu sem a lista de resultados nem o aviso de busca vazia",
)


_HEADERS = MappingProxyType({
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Referer": FRONT_URL,
    "tucujuris-front-url": FRONT_URL,
})


def cjsg_download_manager(
    pesquisa: str,
    paginas=None,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    **kwargs,
) -> list:
    """Download raw results from the TJAP jurisprudence search (multiple pages).

    Returns a list of raw JSON responses (one per page).

    Args:
        sleep_time: Pausa, em segundos, depois de cada requisição; o client
            passa ``self.sleep_time``.
        pesquisa: Search term.
        paginas (list, range, or None): Pages to download (1-based).
            None: downloads all available pages.
        request_fn: HTTP callable that handles retry + raise_for_status — em
            uso normal e ``TJAPScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando backoff exponencial
            para 429/5xx.
        **kwargs: Additional parameters forwarded to ``_build_payload``.

    Raises:
        TJAPSecurityCheckError: O portal pediu o token do Turnstile.
        TJAPApiError: O envelope traz outro erro que não a busca vazia.
        PaginaInesperadaError: A resposta não é página de resultados nem o
            envelope de busca vazia, ou traz os mesmos itens de uma página
            anterior (o portal ignorou o ``offset``; com ``paginas=None``, o
            laço não terminaria).
    """
    # Sem o total, a página vazia é aceita em qualquer posição: a conferência
    # só reprova a resposta que não é de resultados e a página repetida.
    conferencia = ConferenciaDePaginas("TJAP", itens="itens")

    def _get_page(pagina_1based: int) -> dict:
        offset = (pagina_1based - 1) * RESULTS_PER_PAGE
        payload = _build_payload(pesquisa, offset=offset, **kwargs)
        resp = request_fn("POST", BASE_URL, json=payload, headers=_HEADERS, perfil="cjsg")
        resp.encoding = "utf-8"
        try:
            data = resp.json()
        except ValueError:  # HTML no lugar do JSON (manutenção, página de erro)
            data = None
        if isinstance(data, dict):
            _raise_for_error_envelope(data)
        exigir_pagina(data, _RESULTADOS, pagina=pagina_1based, url=BASE_URL)
        conferencia.conferir(pagina_1based, _n_itens(data), chaves=_ids(data), url=BASE_URL)
        time.sleep(sleep_time)
        # exigir_pagina já recusou o que não é a página de resultados (um dict).
        return cast(dict, data)

    if paginas is None:
        first = _get_page(1)
        resultados = [first]
        items = first.get("dados", [])
        if len(items) < RESULTS_PER_PAGE:
            return resultados

        page = 2
        while True:
            logger.info("TJAP: downloading page %d...", page)
            data = _get_page(page)
            resultados.append(data)
            items = data.get("dados", [])
            if len(items) < RESULTS_PER_PAGE:
                break
            page += 1
        return resultados

    # Sem o total, a seleção não é cortada: a página além do fim volta vazia.
    resultados = []
    for pagina_1based in tqdm(paginas_unicas(paginas), desc="Baixando CJSG TJAP"):
        resultados.append(_get_page(pagina_1based))
    return resultados
