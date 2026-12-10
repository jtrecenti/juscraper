"""Downloads raw results from the TJAP jurisprudence search (Tucujuris)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, cast

from tqdm import tqdm

from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.parse_utils import corpo_json
from juscraper.utils.pagination import ConferenciaDePaginas, PaginaEsperada, exigir_pagina, paginas_unicas
from juscraper.utils.pagination.chaves import chaves_canonicas

from .exceptions import TJAPApiError, TJAPSecurityCheckError
from .schemas import InputCJSGTJAP

if TYPE_CHECKING:
    from collections.abc import Callable

    import pandas as pd

    from juscraper.utils.pagination.retomada import PaginaGravada, Retomada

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


@dataclass
class _DestinoDasPaginas:
    """Para onde vão as páginas do ``cjsg``: a lista do retorno ou, com ``retomada``, a pasta."""

    retomada: Retomada | None
    ler_parcial: Callable[[list], pd.DataFrame] | None
    resultados: list = field(default_factory=list)
    gravadas: dict[int, PaginaGravada] = field(init=False)

    def __post_init__(self) -> None:
        if self.retomada is not None and self.ler_parcial is None:
            raise TypeError("cjsg_download_manager: a retomada exige 'ler_parcial', a tabela que vai para a pasta.")
        self.gravadas = {} if self.retomada is None else self.retomada.gravadas()

    def itens_gravados(self, pagina: int) -> int | None:
        """Os itens da página já na pasta; ``None`` se ela falta."""
        gravada = self.gravadas.get(pagina)
        return None if gravada is None else gravada.n_itens

    def guardar(self, pagina: int, data: dict) -> int:
        """Guarda a página baixada e devolve quantos itens ela tem."""
        n_itens = len(data.get("dados", []))
        if self.retomada is not None and self.ler_parcial is not None:
            self.retomada.gravar(pagina, self.ler_parcial([data]), chaves_canonicas((n_itens, _ids(data))))
        else:
            self.resultados.append(data)
        return n_itens


def cjsg_download_manager(
    inp: InputCJSGTJAP,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    ler_parcial: Callable[[list], pd.DataFrame] | None = None,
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
        sleep_time: Intervalo mínimo, em segundos, do fim de uma requisição
            ao começo da seguinte; o client passa ``self.sleep_time``.
        retomada: A pasta da coleta retomável: cada página vai para ela como
            a tabela do ``cjsg``, e a gravada não é pedida de novo, nem espera
            ``sleep_time``. Sem o total no portal, a página curta gravada
            encerra a busca com ``paginas=None``. Com ela, o retorno é vazio:
            o resultado está na pasta.
        ler_parcial: A tabela do ``cjsg`` de uma página, a que vai para a
            pasta; obrigatória com ``retomada``.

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
    destino = _DestinoDasPaginas(retomada, ler_parcial)
    if retomada is not None and paginas is not None:
        retomada.ordenar(list(paginas_unicas(paginas)))  # a leitura da pasta segue a ordem pedida
    for gravada_n, gravada in destino.gravadas.items():
        conferencia.registrar(gravada_n, gravada.chaves)

    intervalo = IntervaloEntrePedidos()

    def _get_page(pagina_1based: int) -> dict:
        offset = (pagina_1based - 1) * RESULTS_PER_PAGE
        payload = _build_payload(inp, offset=offset)
        with intervalo.pedido(sleep_time):
            resp = request_fn("POST", BASE_URL, json=payload, headers=_HEADERS, perfil="cjsg")
        resp.encoding = "utf-8"
        data = corpo_json(resp)
        if isinstance(data, dict):
            _raise_for_error_envelope(data)
        pagina = cast(dict, exigir_pagina(data, _RESULTADOS, pagina=pagina_1based, url=BASE_URL))
        conferencia.conferir(pagina_1based, _n_itens(pagina), chaves=_ids(pagina), url=BASE_URL)
        return pagina

    def _obter(pagina_1based: int) -> int:
        """Baixa a página (ou a lê da pasta) e devolve quantos itens ela tem."""
        gravados = destino.itens_gravados(pagina_1based)
        return destino.guardar(pagina_1based, _get_page(pagina_1based)) if gravados is None else gravados

    if paginas is None:
        pagina_1based = 1
        while _obter(pagina_1based) >= RESULTS_PER_PAGE:
            logger.info("TJAP: downloading page %d...", pagina_1based + 1)
            pagina_1based += 1
        return destino.resultados

    # Sem o total, a seleção não é cortada: a página além do fim volta vazia.
    for pagina_1based in tqdm(paginas_unicas(paginas), desc="Baixando CJSG TJAP"):
        _obter(pagina_1based)
    return destino.resultados
