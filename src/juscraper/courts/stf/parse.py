"""Conversao das respostas da API de jurisprudencia do STF em linhas."""
from __future__ import annotations

import pandas as pd

from juscraper.common.avisos import avisar
from juscraper.common.texto import campo_de_texto, clean_document_text
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.tabelas import coerce_iso_date_columns, tabela

# Chaves do ``_source`` renomeadas para os nomes canonicos do projeto. As demais
# (``decisao_texto``, ``inteiro_teor_url``, ``base``, ``orgao_julgador``,
# ``ministro_facet``, ``partes_lista_texto``...) passam como vem da API.
_RENOMEAR = {
    "processo_codigo_completo": "processo",
    "processo_classe_processual_unificada_classe_sigla": "classe",
    "relator_processo_nome": "relator",
    "ementa_texto": "ementa",
    "julgamento_data": "data_julgamento",
    "publicacao_data": "data_publicacao",
}

CAMPO_INTEIRO_TEOR = "inteiro_teor_texto"
"""O texto do acórdão no índice; as monocráticas não o têm."""

AGG_BASE = "base_agg"
"""A agregação que conta os documentos de cada base."""

TIPOS = ("acordaos", "decisoes", "sumulas", "informativos")
"""As bases que :data:`AGG_BASE` conta, com os nomes da resposta; ``decisoes`` são as monocráticas."""

#: Colunas da busca sem resultado. Com resultados, as colunas são as chaves do
#: ``_source`` de cada documento; sem resultado, não há de onde lê-las, e saem
#: só as canônicas de :data:`_RENOMEAR`.
COLUNAS_BUSCA_VAZIA = list(_RENOMEAR.values())


def _inteiro_teor(documento: dict) -> str | None:
    r"""O texto do acórdão em texto puro; ``None`` quando o índice não o tem.

    O ``\f`` que separa as páginas vira quebra de linha, e os outros caracteres de
    controle saem, inclusive o ``\x0b``, que :func:`clean_document_text` trocaria por ``\n``.
    """
    texto = campo_de_texto(documento, CAMPO_INTEIRO_TEOR, documento.get("id"))
    return clean_document_text(texto.replace("\x0b", "")) if texto else None


def _linha(documento: dict) -> dict:
    linha = {
        _RENOMEAR.get(chave, chave): valor for chave, valor in documento.items() if chave != CAMPO_INTEIRO_TEOR
    }
    if CAMPO_INTEIRO_TEOR in documento:
        linha["inteiro_teor"] = _inteiro_teor(documento)
    return linha


def validate_search_response(response: dict) -> None:
    """Rejeita respostas parciais do Elasticsearch, mesmo quando chegam com HTTP 200."""
    result = response["result"]
    timed_out = result.get("timed_out", False)
    failed_shards = result.get("_shards", {}).get("failed", 0)
    if timed_out or failed_shards > 0:
        raise RuntimeError(
            f"A busca do STF retornou uma resposta incompleta: timed_out={timed_out}, "
            f"shards com falha={failed_shards}. Nenhum resultado parcial será devolvido."
        )


def parse_decisoes(respostas: list[dict]) -> list[dict]:
    """Uma linha por documento das respostas de busca, com as chaves de :data:`_RENOMEAR` renomeadas.

    O texto do acórdão, pedido com ``incluir_inteiro_teor``, sai em ``inteiro_teor``.
    """
    return [_linha(hit["_source"]) for resposta in respostas for hit in resposta["result"]["hits"]["hits"]]


def tabela_de_decisoes(linhas: list[dict], *, com_inteiro_teor: bool = False) -> pd.DataFrame:
    """O DataFrame das linhas de :func:`parse_decisoes`, com ``data_julgamento`` e ``data_publicacao`` em ``date``.

    Sem linha, vazio com :data:`COLUNAS_BUSCA_VAZIA`. ``com_inteiro_teor``, a coluna ``inteiro_teor``
    sai sempre, e a resposta com linhas que não a traz emite aviso.
    """
    df = coerce_iso_date_columns(
        tabela(linhas, COLUNAS_BUSCA_VAZIA), ["data_julgamento", "data_publicacao"], com_hora=True
    )
    if com_inteiro_teor and "inteiro_teor" not in df.columns:
        if linhas:
            avisar(
                f"STF: a API não devolveu o campo {CAMPO_INTEIRO_TEOR} em nenhum acórdão; inteiro_teor sai vazio. "
                "O portal pode ter mudado."
            )
        df["inteiro_teor"] = None
    return df


def _baldes(agregacoes: dict, nome: str) -> dict[str, int]:
    """A contagem de cada valor da agregação ``nome``, que vem aninhada num filtro de mesmo nome ou solta."""
    agg = agregacoes[nome]
    buckets = agg.get(nome, agg)["buckets"]
    if isinstance(buckets, dict):
        return {valor: balde["doc_count"] for valor, balde in buckets.items()}
    return {balde["key"]: balde["doc_count"] for balde in buckets}


def parse_contagem(resposta: dict) -> dict[str, int]:
    """Quantos documentos há em cada base, na ordem de :data:`TIPOS`.

    Raises:
        PaginaInesperadaError: A resposta não traz a contagem de alguma delas.
    """
    try:
        por_base = _baldes(resposta["result"]["aggregations"], AGG_BASE)
        return {tipo: por_base[tipo] for tipo in TIPOS}
    except KeyError as exc:
        raise PaginaInesperadaError(
            f"STF: a resposta da busca veio sem a contagem por tipo de documento (falta {exc}).",
            tribunal="STF", etapa="contagem",
        ) from exc


def parse_facetas(resposta: dict) -> list[dict]:
    """Linhas ``faceta``, ``valor``, ``n``: o total e cada valor das agregações.

    As agregações de faceta (ministro, classe, UF, órgão) vêm como lista de baldes,
    e as de base e dos indicadores booleanos, como dicionário.
    """
    resultado = resposta["result"]
    agregacoes = resultado.get("aggregations", {})
    linhas: list[dict] = [{"faceta": "total", "valor": None, "n": resultado["hits"]["total"]["value"]}]
    for nome in agregacoes:
        faceta = nome.removesuffix("_agg")
        linhas.extend({"faceta": faceta, "valor": valor, "n": n} for valor, n in _baldes(agregacoes, nome).items())
    return linhas
