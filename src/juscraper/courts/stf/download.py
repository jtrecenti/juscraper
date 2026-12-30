"""Montagem do corpo de busca da API de jurisprudencia do STF.

O corpo parte do que o proprio portal envia (``payloads/<base>.json``, capturado
de ``jurisprudencia.stf.jus.br/pages/search`` sem o bloco ``highlight``). Manter o
corpo do portal, e nao uma query minima, faz a busca devolver o mesmo conjunto e a
mesma ordem por relevancia que o site: campos pesquisados, pesos, fuzziness e
decaimento por data vem de la. ``build_payload`` so altera o que os filtros pedem e
acrescenta ``id`` como desempate da ordenacao, de modo que, entre documentos com o
mesmo score, a ordem e por ``id`` e nao a do portal.
"""
from __future__ import annotations

import copy
import json
import re
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from .parse import AGG_BASE, CAMPO_INTEIRO_TEOR

if TYPE_CHECKING:
    from .schemas import InputContarDecisoesSTF, _InputBaseSTF, _InputFiltrosSTF

BASE_URL = "https://jurisprudencia.stf.jus.br/api/search/search"

MAX_REGISTROS = 10_000
"""Maior ``from + size`` aceito pela API.

Acima disso ela responde 403 "O maior registro que pode ser acessado em uma busca
e o de numero 10000"; buscas maiores precisam ser divididas por intervalo de datas.
"""

_CAMPO_CLASSE = "processo_classe_processual_unificada_classe_sigla.keyword"
_AGG_CLASSE = "processo_classe_processual_unificada_classe_sigla_agg"
_PAYLOADS_DIR = Path(__file__).parent / "payloads"


@cache
def _template(base: str) -> dict:
    template: dict = json.loads((_PAYLOADS_DIR / f"{base}.json").read_text(encoding="utf-8"))
    return template


_OPERADORES = {"e": "AND", "ou": "OR", "não": "NOT", "nao": "NOT"}
_OPERADOR_RE = re.compile(r"(?<!\S)(e|ou|não|nao)(?!\S)", flags=re.IGNORECASE)


def traduzir_operadores(pesquisa: str) -> str:
    """Converte os operadores do portal para a sintaxe ``query_string`` do Elasticsearch.

    Reproduz a traducao que o portal faz antes de enviar: ``e``, ``ou`` e ``não`` como
    palavras soltas viram ``AND``, ``OR`` e ``NOT``, e ``$`` vira o curinga ``*``
    (``terceiriz$`` -> ``terceiriz*``). Trechos entre aspas passam intactos, porque no
    portal os termos entre aspas perdem a funcao de operador. ``?``, ``~`` e parenteses
    ja sao sintaxe do Elasticsearch e passam como estao. ``adj`` e ``prox``, da pesquisa
    antiga, tambem passam: a busca atual os procura como palavras.
    """
    # Com o grupo de captura, re.split devolve os trechos entre aspas nas posicoes impares.
    trechos = re.split(r'("[^"]*")', pesquisa)
    for i in range(0, len(trechos), 2):
        trechos[i] = _OPERADOR_RE.sub(lambda m: _OPERADORES[m.group(1).lower()], trechos[i].replace("$", "*"))
    return "".join(trechos)


def _adicionar_filtro_data(consulta_bool: dict, campo: str, data_inicio: str | None, data_fim: str | None) -> None:
    if not (data_inicio or data_fim):
        return
    faixa: dict[str, str] = {"format": "ddMMyyyy"}
    if data_inicio:
        faixa["from"] = data_inicio
    if data_fim:
        # ``lte`` com data sem hora cobre o dia final inteiro: o Elasticsearch
        # completa a hora que falta com o fim do dia. Medido em 29/11/2026, na
        # base de decisões: julgadas em 14/03/2024, 280; em 15/03, 230; de
        # 14/03 a 15/03, 510. Publicadas: 226, 391 e 617.
        faixa["lte"] = data_fim
    consulta_bool["filter"].append({"range": {campo: faixa}})


def _aplicar_filtro_classe(corpo: dict, classes: list[str]) -> None:
    filtro = {"terms": {_CAMPO_CLASSE: classes}}
    corpo["post_filter"]["bool"]["must"].append(filtro)
    # A faceta de classe ignora o próprio filtro; todas as outras o respeitam.
    for nome, agregacao in corpo["aggs"].items():
        if nome == _AGG_CLASSE:
            continue
        if "filter" in agregacao:
            agregacao["filter"]["bool"]["must"].append(filtro)
        else:
            corpo["aggs"][nome] = {
                "filter": {"bool": {"must": [filtro]}},
                "aggs": {nome: agregacao},
            }


def _aplicar_filtros(body: dict, filtros: _InputFiltrosSTF) -> None:
    """O termo, as datas e a classe da busca, comuns às páginas e às contagens."""
    consulta_bool = body["query"]["function_score"]["query"]["bool"]
    busca = consulta_bool["filter"][0]["query_string"]
    reforcos = [clausula["query_string"] for clausula in consulta_bool["should"]]

    consulta = traduzir_operadores(filtros.pesquisa) if filtros.pesquisa else "*"
    for clausula in [busca, *reforcos]:
        clausula["query"] = consulta

    if filtros.buscar_em == "inteiro_teor":
        # Mesmos campos e pesos que o portal acrescenta com "pesquisar no inteiro teor".
        busca["fields"].append("inteiro_teor_texto.plural")
        reforcos[0]["fields"].append("inteiro_teor_texto.plural")
        reforcos[1]["fields"].append("inteiro_teor_texto.plural^0.5")

    _adicionar_filtro_data(
        consulta_bool, "julgamento_data", filtros.data_julgamento_inicio, filtros.data_julgamento_fim
    )
    _adicionar_filtro_data(
        consulta_bool, "publicacao_data", filtros.data_publicacao_inicio, filtros.data_publicacao_fim
    )
    if filtros.classe:
        _aplicar_filtro_classe(body, filtros.classe)


def build_contagem_payload(filtros: InputContarDecisoesSTF) -> dict:
    """O corpo de ``contar_decisoes``: a busca sem documentos, só com a faceta que conta cada base.

    A consulta das duas bases só difere nos pesos da relevância, que não mudam a contagem, e a faceta não
    passa pelo ``post_filter`` que escolhe a base: um pedido conta todas.
    """
    body = copy.deepcopy(_template("acordaos"))
    body["aggs"] = {AGG_BASE: body["aggs"][AGG_BASE]}
    _aplicar_filtros(body, filtros)
    body["from"] = body["size"] = 0
    return body


def build_payload(
    filtros: _InputBaseSTF,
    *,
    pagina: int = 1,
    tamanho_pagina: int = 10,
    reference_time: str | None = None,
    incluir_inteiro_teor: bool = False,
) -> dict:
    """O corpo JSON da busca em ``BASE_URL``, compartilhado com o script de captura de samples.

    Args:
        filtros: Entrada validada de ``listar_decisoes`` ou ``listar_facetas``,
            com as datas já em ``ddMMyyyy``.
        pagina: Página 1-based.
        tamanho_pagina: Documentos por página. ``0`` pede só total e agregações.
        reference_time: Referência UTC fixa para o decaimento do score.
            ``None`` mantém o ``now`` do portal.
        incluir_inteiro_teor: Pede também o texto do acórdão, que o portal não pede.

    Raises:
        ValueError: A página pedida começa depois do registro 10.000.
    """
    inicio = (pagina - 1) * tamanho_pagina
    if inicio >= MAX_REGISTROS:
        raise ValueError(
            f"A API do STF so entrega os {MAX_REGISTROS} primeiros registros de uma busca, "
            f"e a pagina {pagina} com {tamanho_pagina} por pagina comeca no registro {inicio + 1}. "
            "Divida a busca por intervalo de datas."
        )

    body = copy.deepcopy(_template(filtros.base))
    if incluir_inteiro_teor:
        body["_source"].append(CAMPO_INTEIRO_TEOR)
    if reference_time is not None:
        body["query"]["function_score"]["functions"][0]["exp"]["julgamento_data"]["origin"] = reference_time
    # O score empata com frequencia (sem pesquisa, todas as decisoes julgadas no mesmo dia
    # tem o mesmo score), e cada pagina e uma requisicao separada: sem desempate, o
    # Elasticsearch nao garante a mesma ordem entre paginas e pode repetir ou pular
    # documentos. ``id`` e keyword ordenavel nas duas bases; ``_id`` a API recusa com 400.
    body["sort"].append({"id": "asc"})
    _aplicar_filtros(body, filtros)

    body["from"] = inicio
    body["size"] = min(tamanho_pagina, MAX_REGISTROS - inicio)
    return body
