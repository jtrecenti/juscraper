"""Leitura das respostas da API do DataJud."""

from __future__ import annotations

import logging
from typing import Any, NamedTuple

from juscraper.common.sob_demanda import pd

from ...common.cnj import cnj_formatado

logger = logging.getLogger(__name__)

#: Colunas da busca sem resultado. Com resultados, o ``_source`` de cada
#: processo vira a linha (:func:`parse_datajud_api_response`); sem resultado, não há ``_source`` de onde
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


#: Os dicionários do ``_source`` que saem abertos, uma coluna por chave (#12): o ``nome`` em texto, na
#: coluna das buscas dos tribunais, e o código ao lado. A chave fora da lista sai em ``<coluna>_<chave>``.
_DICIONARIOS: dict[str, dict[str, str]] = {
    "classe": {"nome": "classe", "codigo": "classe_codigo"},
    "orgaoJulgador": {
        "nome": "orgao_julgador",
        "codigo": "orgao_julgador_codigo",
        "codigoMunicipioIBGE": "orgao_julgador_codigo_municipio_ibge",
    },
}


def _campo(valor: object, chave: str) -> object:
    """A ``chave`` do dicionário; o valor que não é dicionário conta como o ``nome``."""
    if isinstance(valor, dict):
        return valor.get(chave)
    return valor if chave == "nome" else None


def _abrir_dicionario(tabela: pd.DataFrame, chave_api: str, colunas: dict[str, str]) -> None:
    """Troca a coluna de dicionários ``chave_api`` por uma coluna por chave (``colunas``), no mesmo lugar."""
    if chave_api not in tabela.columns:
        return
    posicao = list(tabela.columns).index(chave_api)
    valores = tabela.pop(chave_api)
    nome = colunas["nome"]
    chaves = dict.fromkeys([*colunas, *(c for v in valores if isinstance(v, dict) for c in v)])
    for deslocamento, chave in enumerate(chaves):
        tabela.insert(
            posicao + deslocamento,
            colunas.get(chave, f"{nome}_{chave}"),
            # ``object``: o código que falta numa linha não faz os das outras virarem ``float``.
            pd.Series([_campo(v, chave) for v in valores], index=tabela.index, dtype=object),
        )


def parse_datajud_api_response(
    api_response_json: dict[str, Any] | None,
    *,
    mostrar_movs: bool = True,
) -> pd.DataFrame:
    """Um processo por hit, do ``_source``, com o número em ``processo``; sem hits, só a coluna ``processo``.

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

    fontes = (_source_do_hit(hit) for hit in hits)
    if not mostrar_movs:
        fontes = ({k: v for k, v in fonte.items() if k not in ("movimentacoes", "movimentos")} for fonte in fontes)
    # O número, a classe e o órgão julgador no nome e no formato das buscas dos tribunais, para a
    # junção (#12); o número sem 20 dígitos sai como a API o manda. As demais colunas mantêm o nome
    # da API, em camelCase, e ``assuntos`` segue a lista de dicionários: a API não diz qual é o principal.
    tabela = pd.DataFrame(list(fontes)).rename(columns={"numeroProcesso": "processo"})
    if "processo" in tabela.columns:
        tabela["processo"] = tabela["processo"].map(cnj_formatado)
    if mostrar_movs and "movimentos" not in tabela.columns:
        tabela["movimentos"] = None  # pedidos, e nenhum registro da resposta os tem
    for chave_api, colunas in _DICIONARIOS.items():
        _abrir_dicionario(tabela, chave_api, colunas)
    return tabela
