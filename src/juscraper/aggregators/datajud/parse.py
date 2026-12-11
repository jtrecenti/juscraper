"""Functions for parsing DATAJUD API responses."""
import logging
from typing import Any, NamedTuple

import pandas as pd

logger = logging.getLogger(__name__)

#: Colunas da busca sem resultado. Com resultados, o ``_source`` de cada
#: processo vira a linha como vem; sem resultado, não há ``_source`` de onde
#: ler as chaves, e sai só a coluna garantida do ``OutputListarProcessosDataJud``.
COLUNAS_BUSCA_VAZIA = ["numeroProcesso"]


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
    """``count`` e ``relation`` de ``hits.total`` na resposta de ``contar_processos``.

    A página 1 de ``listar_processos`` passa pela mesma regra.

    Raises:
        TypeError: JSON na forma errada: resposta que não é objeto, sem o
            objeto ``hits.total``, com ``value`` que não é inteiro ou
            ``relation`` fora de ``"eq"``/``"gte"``. A contagem a converte em
            linha ``json_invalido``, em vez de levantar ou inventar ``count=0``.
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


def parse_datajud_api_response(
    api_response_json: dict[str, Any] | None,
    *,
    mostrar_movs: bool = True,
) -> pd.DataFrame:
    """Converte a resposta JSON do DataJud em um DataFrame.

    Respostas malformadas geram exceção de parsing, em vez de serem tratadas
    como buscas sem resultados.

    Args:
        api_response_json: Resposta JSON da API,
            obtida por ``call_datajud_api``.
        mostrar_movs: Inclui movimentações no DataFrame quando verdadeiro.

    Returns:
        Processos encontrados. Retorna um DataFrame vazio, só com a coluna
            ``numeroProcesso``, quando a resposta é ``None`` ou ``hits.hits``
            é uma lista vazia.

    Raises:
        TypeError: Quando a resposta não for objeto, ``hits.hits`` não for uma
            lista, ou um elemento dela ou o seu ``_source`` não for objeto.
        ValueError: Quando um hit não contiver ``_source``.
    """
    if api_response_json is None:
        logger.warning("Received None for API response, cannot parse.")
        return pd.DataFrame(columns=COLUNAS_BUSCA_VAZIA)

    hits = _lista_de_hits(api_response_json)
    if not hits:
        logger.info("No 'hits' found in API response.")
        return pd.DataFrame(columns=COLUNAS_BUSCA_VAZIA)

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
            processos.append(processo_data_filtered)
        else:
            processos.append(processo_data)  # Include all fields

    return pd.DataFrame(processos)
