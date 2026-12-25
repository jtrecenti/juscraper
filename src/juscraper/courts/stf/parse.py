"""Conversao das respostas da API de jurisprudencia do STF em linhas."""
from __future__ import annotations

import re

import pandas as pd

from juscraper.common.avisos import avisar
from juscraper.common.texto import campo_de_texto, clean_document_text, normalizar_texto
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

_CONTROLES_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

#: Colunas da busca sem resultado. Com resultados, as colunas são as chaves do
#: ``_source`` de cada documento; sem resultado, não há de onde lê-las, e saem
#: só as canônicas de :data:`_RENOMEAR`.
COLUNAS_BUSCA_VAZIA = list(_RENOMEAR.values())


def _normalizar_campo(chave: str, valor: object) -> object:
    r"""Normaliza os campos de texto corrido (``*_texto`` e ``acordao_ata``), que vem com ``\r\n``.

    Alguns, como ``documental_legislacao_citada_texto``, sao listas de textos.
    Os ``*_html`` ficam como vem.
    """
    if not (chave.endswith("_texto") or chave == "acordao_ata"):
        return valor
    if isinstance(valor, list):
        return [normalizar_texto(item) for item in valor]
    return normalizar_texto(valor)


def _inteiro_teor(documento: dict) -> str | None:
    r"""O texto do acórdão em texto puro; ``None`` quando o índice não o tem.

    O ``\f`` que separa as páginas vira quebra de linha, e os outros caracteres de
    controle saem: o ``DataFrame.to_excel`` recusa a célula com eles.
    """
    texto = campo_de_texto(documento, CAMPO_INTEIRO_TEOR, documento.get("id"))
    return clean_document_text(_CONTROLES_RE.sub("", texto.replace("\f", "\n"))) if texto else None


def _linha(documento: dict) -> dict:
    linha = {
        _RENOMEAR.get(chave, chave): _normalizar_campo(chave, valor)
        for chave, valor in documento.items()
        if chave != CAMPO_INTEIRO_TEOR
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

    Os campos ``*_texto`` e ``acordao_ata`` passam por :func:`normalizar_texto`. O texto do
    acórdão, pedido com ``incluir_inteiro_teor``, sai em ``inteiro_teor``.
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


def parse_contagem(resposta: dict) -> list[dict]:
    """Linhas ``faceta``, ``valor``, ``n``: o total e cada bucket das agregacoes.

    As agregacoes de faceta (ministro, classe, UF, orgao) vem aninhadas num filtro,
    ``{"doc_count", "<nome>": {"buckets": [{"key", "doc_count"}]}}``. As de base e dos
    indicadores booleanos vêm como ``filters``, também aninhados quando há filtro de classe.
    """
    resultado = resposta["result"]
    linhas: list[dict] = [{"faceta": "total", "valor": None, "n": resultado["hits"]["total"]["value"]}]
    for nome, agg in resultado.get("aggregations", {}).items():
        buckets = agg.get(nome, agg)["buckets"]
        if isinstance(buckets, dict):
            pares = [(chave, bucket["doc_count"]) for chave, bucket in buckets.items()]
        else:
            pares = [(bucket["key"], bucket["doc_count"]) for bucket in buckets]
        faceta = nome.removesuffix("_agg")
        linhas.extend({"faceta": faceta, "valor": valor, "n": n} for valor, n in pares)
    return linhas
