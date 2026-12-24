"""Leitura das respostas da API do DataJud."""
import logging
from typing import Any, NamedTuple

import pandas as pd

from ...common.cnj import cnj_formatado

logger = logging.getLogger(__name__)

#: Colunas da busca sem resultado. Com resultados, o ``_source`` de cada
#: processo vira a linha (:func:`linha_do_processo`); sem resultado, não há ``_source`` de onde
#: ler as chaves, e sai só a coluna garantida do ``OutputListarProcessosDataJud``.
COLUNAS_BUSCA_VAZIA = ["processo"]


def tabela_vazia() -> pd.DataFrame:
    """A tabela da busca sem resultado, com :data:`COLUNAS_BUSCA_VAZIA`."""
    return pd.DataFrame(columns=COLUNAS_BUSCA_VAZIA)


def _envelope_hits(api_response: object) -> dict[str, Any] | None:
    """O objeto ``hits`` da resposta, ou ``None`` sem ele.

    Raises:
        TypeError: Quando a resposta não é um objeto JSON.
    """
    if not isinstance(api_response, dict):
        raise TypeError("Resposta DataJud deve ser um objeto JSON.")
    hits = api_response.get("hits")
    return hits if isinstance(hits, dict) else None


class TotalDaConsulta(NamedTuple):
    """``hits.total`` validado por :func:`contagem_da_resposta`; quem o recebe não confere de novo."""

    value: int
    relation: str


def contagem_da_resposta(api_response: object) -> TotalDaConsulta:
    """``hits.total`` da contagem e da página 1 de ``listar_processos``.

    Raises:
        TypeError: Sem o objeto ``hits.total``, com ``value`` que não é
            inteiro ou ``relation`` fora de ``"eq"``/``"gte"``.
    """
    hits = _envelope_hits(api_response)
    total = hits.get("total") if hits is not None else None
    if not isinstance(total, dict):
        raise TypeError("Campo 'hits.total' da resposta DataJud deve ser um objeto.")
    value, relation = total.get("value"), total.get("relation", "eq")
    # ``bool`` herda de ``int``: ``True`` não é contagem.
    if not isinstance(value, int) or isinstance(value, bool) or relation not in ("eq", "gte"):
        raise TypeError(f"Campo 'hits.total' da resposta DataJud fora do formato: {total!r}.")
    return TotalDaConsulta(value, relation)


def _lista_de_hits(api_response: object) -> list[Any]:
    """``hits.hits`` da resposta; fora do formato, ``TypeError``."""
    envelope = _envelope_hits(api_response)
    hits = envelope.get("hits") if envelope is not None else None
    if not isinstance(hits, list):
        raise TypeError("Campo 'hits.hits' da resposta DataJud deve ser uma lista.")
    return hits


def _source_do_hit(hit: object) -> dict[str, Any]:
    """O ``_source`` de um item de ``hits.hits``; fora do formato, ``TypeError`` ou ``ValueError``."""
    if not isinstance(hit, dict):
        raise TypeError(f"Item de 'hits.hits' da resposta DataJud deve ser um objeto: {hit!r}.")
    processo_data = hit.get("_source")
    if processo_data is None:
        raise ValueError(f"Hit sem campo '_source': {hit.get('_id', 'N/A')}")
    if not isinstance(processo_data, dict):
        # Sem a checagem, um texto viraria coluna ``0`` com ``mostrar_movs=True``.
        raise TypeError(f"Campo '_source' do hit {hit.get('_id', 'N/A')} deve ser um objeto.")
    return processo_data


def _coluna(chave: str, valor: object) -> tuple[str, object]:
    if chave != "numeroProcesso":
        return chave, valor
    return "processo", cnj_formatado(valor)


def linha_do_processo(fonte: dict[str, Any]) -> dict[str, Any]:
    """O ``_source`` como linha, com o ``numeroProcesso`` em ``processo``, no formato CNJ.

    É o nome e o formato do número nas buscas dos tribunais, para a junção (#12). O número sem
    20 dígitos sai como a API o manda. As demais chaves passam como vieram, em camelCase.
    """
    return dict(_coluna(chave, valor) for chave, valor in fonte.items())


def parse_datajud_api_response(
    api_response_json: dict[str, Any] | None,
    *,
    mostrar_movs: bool = True,
) -> pd.DataFrame:
    """Um processo por hit, do ``_source`` (:func:`linha_do_processo`); sem hits, só a coluna ``processo``.

    A resposta fora do formato levanta ``TypeError`` (o hit sem ``_source``,
    ``ValueError``), em vez de passar por busca sem resultado.
    """
    if api_response_json is None:
        logger.warning("Received None for API response, cannot parse.")
        return tabela_vazia()

    hits = _lista_de_hits(api_response_json)
    if not hits:
        logger.info("No 'hits' found in API response.")
        return tabela_vazia()

    processos = []
    for hit in hits:
        processo_data = _source_do_hit(hit)

        # Handle 'movimentacoes' based on mostrar_movs flag
        if not mostrar_movs:
            # Create a new dict excluding movimentacoes to avoid modifying original
            processo_data_filtered = {
                key: value for key, value in processo_data.items()
                if key not in ["movimentacoes", "movimentos"]  # Check for both common keys
            }
            processos.append(linha_do_processo(processo_data_filtered))
        else:
            processos.append(linha_do_processo(processo_data))  # Include all fields

    return pd.DataFrame(processos)
