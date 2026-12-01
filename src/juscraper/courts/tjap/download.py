"""Downloads raw results from the TJAP jurisprudence search (Tucujuris)."""
import logging
import time
from types import MappingProxyType
from typing import cast

from tqdm import tqdm

from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import corpo_json
from juscraper.utils.pagination import ConferenciaDePaginas, PaginaEsperada, exigir_pagina, paginas_unicas

from .exceptions import TJAPApiError, TJAPSecurityCheckError
from .schemas import InputCJSGTJAP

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


def _build_payload(inp: InputCJSGTJAP, offset: int = 0) -> dict:
    """Monta o corpo JSON da API de pesquisa do TJAP.

    Os filtros vazios ficam de fora do corpo; ``tipo_jurisprudencia`` vai
    sempre ``None``.

    Args:
        inp: Entrada validada de ``cjsg``.
        offset: Registro inicial; ``0`` (a primeira página) não vai no corpo.

    Returns:
        O corpo JSON da requisição.
    """
    payload: dict = {
        "orgao": inp.orgao,
        "ementa": inp.pesquisa,
        "votacao": inp.votacao,
        "tipo_jurisprudencia": None,
    }

    if offset > 0:
        payload["offset"] = offset
    if inp.numero_processo:
        payload["numeroCNJ"] = inp.numero_processo
    if inp.numero_acordao:
        payload["numeroAcordao"] = inp.numero_acordao
    if inp.numero_ano:
        payload["numeroAno"] = inp.numero_ano
    if inp.palavras_exatas:
        payload["palavrasExatas"] = True
    if inp.relator:
        payload["relator"] = inp.relator
    if inp.secretaria:
        payload["secretaria"] = inp.secretaria
    if inp.classe:
        payload["classe"] = inp.classe
    if inp.origem:
        payload["origem"] = inp.origem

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
    inp: InputCJSGTJAP,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
) -> list:
    """Baixa os resultados brutos da pesquisa de jurisprudência do TJAP (várias páginas).

    Devolve a lista das respostas JSON brutas, uma por página.

    Args:
        inp: Entrada validada de ``cjsg``: o termo, os filtros que vão no
            corpo (:func:`_build_payload`) e ``paginas`` (1-based; ``None``
            baixa todas as disponíveis).
        request_fn: HTTP callable that handles retry + raise_for_status — em
            uso normal e ``TJAPScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando backoff exponencial
            para 429/5xx.
        sleep_time: Pausa, em segundos, depois de cada requisição; o client
            passa ``self.sleep_time``.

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
    paginas = inp.paginas_normalizadas

    def _get_page(pagina_1based: int) -> dict:
        offset = (pagina_1based - 1) * RESULTS_PER_PAGE
        payload = _build_payload(inp, offset=offset)
        resp = request_fn("POST", BASE_URL, json=payload, headers=_HEADERS, perfil="cjsg")
        resp.encoding = "utf-8"
        data = corpo_json(resp)
        if isinstance(data, dict):
            _raise_for_error_envelope(data)
        pagina = cast(dict, exigir_pagina(data, _RESULTADOS, pagina=pagina_1based, url=BASE_URL))
        conferencia.conferir(pagina_1based, _n_itens(pagina), chaves=_ids(pagina), url=BASE_URL)
        time.sleep(sleep_time)
        return pagina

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
