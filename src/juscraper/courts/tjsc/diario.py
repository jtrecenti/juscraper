"""Busca no Diário da Justiça eletrônico do TJSC: um GET que devolve JSON, com uma página do diário por resultado."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from juscraper.common.sob_demanda import pd
from juscraper.common.texto import clean_document_text
from juscraper.core.corpo_json import exigir_json
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.tabelas import coerce_iso_date_and_datetime_columns, tabela
from juscraper.utils.pagination import RespostaJson, Retomada, baixar_paginas_pedidas
from juscraper.utils.pagination.laco import OpcoesDoLaco

from .schemas import InputListarDiarioTJSC

DIARIO_URL = "https://busca.tjsc.jus.br/dje-consulta/rest"
BUSCA_URL = f"{DIARIO_URL}/busca"
#: O máximo do portal, que responde com 20 também a ``ps=50`` e ``ps=100`` (28/12/2026).
POR_PAGINA = 20
#: Perfil HTTP da busca, declarado em ``TJSCScraper.perfis_http``.
PERFIL_DIARIO = "diario"

RESPOSTA = RespostaJson(
    ("cabecalhoResposta", "totalEncontrados"), ("resultados",), lambda resultado: resultado["documento"]["id"]
)

COLUNAS_DIARIO = [
    "id_pagina", "edicao", "data_disponibilizacao", "data_hora_disponibilizacao", "caderno", "pagina", "texto", "url",
]


def build_diario_params(inp: InputListarDiarioTJSC, pagina: int) -> dict[str, Any]:
    """A querystring da ``pagina`` (1-based), da edição mais nova para a mais antiga.

    O campo ``ou`` do formulário fica de fora: com outra palavra na busca, ele não filtra.
    """
    # Os cadernos se somam: na edição 3074, um com 469 páginas e outro com 30 deram 499 juntos (28/12/2026).
    filtros = [f"caderno:{caderno}" for caderno in inp.caderno or []]
    if inp.edicao is not None:
        filtros.append(f"edicao:{inp.edicao}")
    return {
        "q": inp.pesquisa,
        "frase": "",
        "ou": "",
        "not": "",
        "pg": pagina,
        "ps": POR_PAGINA,
        # O empate dentro da edição sai na ordem das páginas dela, a mesma entre um pedido e outro.
        "sort": "Data de Disponibilização",
        # O ``requests`` deixa de fora a lista vazia e o ``None``.
        "filtros": filtros,
        "dtIni": inp.data_disponibilizacao_inicio,
        "dtFim": inp.data_disponibilizacao_fim,
    }


def baixar_diario(
    inp: InputListarDiarioTJSC,
    *,
    request_fn: RequestFn,
    sleep_time: float,
    intervalo: IntervaloEntrePedidos,
    retomada: Retomada | None = None,
) -> list[dict[str, Any]]:
    """As respostas das páginas pedidas; com ``retomada``, elas vão para a pasta, e a lista volta vazia."""

    def buscar(pagina: int) -> dict[str, Any]:
        resposta = request_fn("GET", BUSCA_URL, params=build_diario_params(inp, pagina), perfil=PERFIL_DIARIO)
        dados: dict[str, Any] = exigir_json(resposta, dict)
        return dados

    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        buscar,
        lambda dados: RESPOSTA.contagem(dados, resultados_por_pagina=POR_PAGINA, tribunal="TJSC"),
        OpcoesDoLaco(
            tribunal="TJSC",
            ler_parcial=tabela_do_diario,
            sleep_time=sleep_time,
            itens_da_pagina=RESPOSTA.itens_da_pagina,
            itens="páginas do diário",
            retomada=retomada,
            intervalo=intervalo,
        ),
    )


def _linha(documento: dict[str, Any]) -> dict[str, Any]:
    endereco = {
        "edicao": documento["edicao"], "cdCaderno": documento["cdCaderno"], "pagina": documento["pagina"],
    }
    return {
        "id_pagina": documento["id"],
        "edicao": documento["edicao"],
        # O portal chama o campo de ``dtPublicacao``, mas a tela o mostra como a disponibilização, que é a data
        # impressa na edição; a publicação é o dia útil seguinte.
        "data_disponibilizacao": documento["dtPublicacao"],
        "caderno": documento["caderno"],
        "pagina": documento["pagina"],
        "texto": clean_document_text(documento.get("integra")),
        "url": f"{DIARIO_URL}/diario/pagina?{urlencode(endereco)}",
    }


def tabela_do_diario(respostas: list[dict[str, Any]]) -> pd.DataFrame:
    """Uma linha por página do diário, na ordem do portal."""
    linhas = [_linha(item["documento"]) for dados in respostas for item in RESPOSTA.lista(dados) or []]
    return coerce_iso_date_and_datetime_columns(tabela(linhas, COLUNAS_DIARIO), ["data_disponibilizacao"])
