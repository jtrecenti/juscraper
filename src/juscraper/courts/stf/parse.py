"""Conversao das respostas da API de jurisprudencia do STF em linhas."""
from __future__ import annotations

import re

from juscraper.common.avisos import avisar
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import campo_de_texto, clean_document_text
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.tabelas import coerce_iso_date_columns, tabela
from juscraper.utils.pagination import contagem_json

from .exceptions import LinhaComVariasDecisoesWarning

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

COLUNAS_MESMO_SENTIDO = (
    "documental_acordao_mesmo_sentido_lista_texto",
    "documental_decisao_mesmo_sentido_lista_texto",
)
"""A lista "no mesmo sentido" de cada base: as decisões iguais que o portal não mostra em linha própria."""

# O começo de cada decisão da lista: a classe, o número e os incidentes ("ARE 1439105 AgR-ED"). Para antes de
# "PROCESSO ELETRÔNICO", e as outras linhas da decisão (o julgamento e o DJe) vêm recuadas.
_DECISAO_DA_LISTA = re.compile(r"[A-Za-z]+ \d+(?: (?![A-ZÀ-Ú]{5,}\b)[A-Za-z]\S*)*")

AGG_BASE = "base_agg"
"""A agregação que conta os documentos de cada base."""

TIPOS = ("acordaos", "decisoes", "sumulas", "informativos")
"""As bases que :data:`AGG_BASE` conta, com os nomes da resposta; ``decisoes`` são as monocráticas."""

#: Colunas da busca sem resultado. Com resultados, as colunas são as chaves do
#: ``_source`` de cada documento; sem resultado, não há de onde lê-las, e saem
#: só as canônicas de :data:`_RENOMEAR` e a que o ``baixar_acordaos`` lê.
COLUNAS_BUSCA_VAZIA = [*_RENOMEAR.values(), "inteiro_teor_url"]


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
    sai sempre, e a resposta com linhas que não a traz emite aviso. ``n_decisoes`` e ``processos_mesmo_sentido``
    vêm de :func:`com_decisoes_da_linha`.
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
    return com_decisoes_da_linha(df)


def _textos_das_listas(df: pd.DataFrame) -> list[str]:
    """O texto da lista "no mesmo sentido" de cada linha; ``""`` na que não a tem."""
    listas = [df[coluna] for coluna in COLUNAS_MESMO_SENTIDO if coluna in df.columns]
    if not listas:
        return [""] * len(df)
    return ["\n".join(t for t in textos if isinstance(t, str)).strip() for textos in zip(*listas, strict=True)]


def com_decisoes_da_linha(df: pd.DataFrame) -> pd.DataFrame:
    """Acrescenta ``n_decisoes`` e ``processos_mesmo_sentido``, lidas das listas de :data:`COLUNAS_MESMO_SENTIDO`."""
    processos = [
        [achado.group() for linha in texto.splitlines() if (achado := _DECISAO_DA_LISTA.match(linha))]
        for texto in _textos_das_listas(df)
    ]
    return df.assign(
        n_decisoes=pd.Series([1 + len(p) for p in processos], index=df.index, dtype="int64"),
        processos_mesmo_sentido=pd.Series(processos, index=df.index, dtype="object"),
    )


def avisar_linhas_com_varias_decisoes(df: pd.DataFrame) -> None:
    """Avisa quantas linhas de :func:`com_decisoes_da_linha` valem por mais de uma decisão, e quantas são ao todo."""
    com_lista = df["n_decisoes"] > 1
    if com_lista.any():
        avisar(
            f"STF: {com_lista.sum()} de {len(df)} linha(s) valem por mais de uma decisão, porque o portal junta as "
            f"iguais: são {df['n_decisoes'].sum()} decisões ao todo. Some n_decisoes para contar e procure o "
            "processo também em processos_mesmo_sentido.",
            LinhaComVariasDecisoesWarning,
        )
    ilegiveis = sum(bool(texto) and not lida for texto, lida in zip(_textos_das_listas(df), com_lista, strict=True))
    if ilegiveis:
        avisar(
            f"STF: a lista de decisões no mesmo sentido de {ilegiveis} linha(s) não foi lida, e n_decisoes conta a "
            "menos nelas. O portal pode ter mudado."
        )


def parse_contagem(resposta: dict) -> dict[str, int]:
    """Quantos documentos há em cada base, na ordem de :data:`TIPOS`.

    Raises:
        PaginaInesperadaError: A resposta não traz a contagem de alguma delas.
    """
    agregacao = resposta["result"].get("aggregations", {}).get(AGG_BASE, {})
    agregacao = agregacao.get(AGG_BASE, agregacao)  # com o filtro de classe, vem aninhada nele
    contagem = {
        tipo: n for tipo in TIPOS if (n := contagem_json(agregacao, "buckets", tipo, "doc_count")) is not None
    }
    if faltam := [tipo for tipo in TIPOS if tipo not in contagem]:
        raise PaginaInesperadaError(
            f"STF: a resposta da busca veio sem a contagem de {', '.join(faltam)}.", tribunal="STF", etapa="contagem"
        )
    return contagem


def parse_facetas(resposta: dict) -> list[dict]:
    """Linhas ``faceta``, ``valor``, ``n``: o total e cada valor das agregações.

    As agregações de faceta (ministro, classe, UF, órgão) vêm como lista de baldes,
    e as de base e dos indicadores booleanos, como dicionário.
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
