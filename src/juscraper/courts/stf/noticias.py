"""Notícias do portal do STF, pela API do WordPress em que ele publica."""
from __future__ import annotations

import re
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from juscraper.common.datas import ler_data_e_hora_iso, ler_limite
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import clean_html, html_para_texto, palavras
from juscraper.core.corpo_json import exigir_json
from juscraper.core.tabelas import tabela
from juscraper.utils.pagination import RespostaJson

if TYPE_CHECKING:
    import requests

    from .schemas import InputListarNoticiasSTF

NOTICIAS_URL = "https://noticias.stf.jus.br/wp-json/wp/v2/postsnoticias"

# O máximo do WordPress. A página de 100 veio em 1,5 s, com 270 a 480 kB (27/12/2026).
POR_PAGINA = 100

_INSTANTE = "%Y-%m-%dT%H:%M:%S"

#: Onde a resposta de :func:`ler_resposta` traz a contagem, as notícias e o ``id`` de cada uma.
RESPOSTA = RespostaJson(("total",), ("noticias",), "id")

COLUNAS_NOTICIAS = [
    "id_noticia", "data_publicacao", "data_hora_publicacao", "titulo", "resumo", "texto", "url",
]


# O WordPress procura cada termo em separado, e não a frase; com mais de nove, procura o texto inteiro de uma vez.
_MAX_TERMOS = 9


def busca_do_portal(pesquisa: str) -> str:
    """Os termos que vão ao portal, que acha toda notícia com todos eles; :func:`filtrar_pelo_termo` tira as demais.

    O número vai em grupos de três dígitos, que casam com ``"349703"`` e ``"349.703"``,
    e o ordinal, sem a letra: para o portal, ``"1a"`` e ``"1ª"`` são diferentes, e as
    notícias usam as duas. Medido em 27 e 29/12/2026, em recortes de 2002, 2008 e 2021:
    das notícias que o filtro local acha no período inteiro, a busca do portal não
    perdeu nenhuma.

    Examples: Exemplo
        >>> busca_do_portal("(RE) 349.703")
        're 349 703'
        >>> busca_do_portal("§ 1º do art. 5º")
        '1 do art 5'
    """
    # O "§" e o "nº" viram letras ("ss", "no") que a notícia não tem.
    sem_sinais = re.sub("[§°ºª]", " ", pesquisa)
    sem_ordinais = re.sub(r"(?<=\d)[oa]\b", "", palavras(sem_sinais))
    termos = re.sub(r"(?<=\d)(?=(?:\d{3})+(?!\d))", " ", sem_ordinais).split()
    return " ".join(list(dict.fromkeys(termos))[:_MAX_TERMOS])


def ler_resposta(resposta: requests.Response) -> dict[str, Any]:
    """A lista da API com o total da busca, que só vem no cabeçalho."""
    total = resposta.headers.get("X-WP-Total", "")
    return {
        "total": int(total) if total.isdecimal() else None,
        "noticias": exigir_json(resposta, list, url=resposta.url),
    }


def e_alem_da_ultima(erro: requests.HTTPError) -> bool:
    """Se o erro é o 400 com que a API responde à página depois da última."""
    return erro.response is not None and "rest_post_invalid_page_number" in erro.response.text


def build_noticias_params(inp: InputListarNoticiasSTF, pagina: int) -> dict[str, Any]:
    """A querystring da ``pagina`` (1-based), da notícia mais nova para a mais antiga."""
    params: dict[str, Any] = {
        "per_page": POR_PAGINA,
        "page": pagina,
        "orderby": "date",
        "order": "desc",
        "_fields": "id,date,link,title,excerpt,content",
    }
    if inp.pesquisa:
        params["search"] = busca_do_portal(inp.pesquisa)
    # O ``after`` e o ``before`` deixam de fora o instante que recebem, na hora de Brasília e em segundos, como a
    # ``date`` da notícia. Medido em 27/12/2026: 29, 30 e 31/12/2008 têm 6, 3 e 6 notícias, e os três dias juntos, 15.
    formato = inp.BACKEND_DATE_FORMAT
    inicio = ler_limite(inp.data_publicacao_inicio, formato, "data_publicacao_inicio")
    fim = ler_limite(inp.data_publicacao_fim, formato, "data_publicacao_fim")
    if inicio is not None:
        params["after"] = (inicio - timedelta(seconds=1)).strftime(_INSTANTE)
    if fim is not None:
        params["before"] = (fim + timedelta(days=1)).strftime(_INSTANTE)
    return params


def _noticia(item: dict[str, Any]) -> dict[str, Any]:
    dia, instante = ler_data_e_hora_iso(item["date"])
    return {
        "id_noticia": item["id"],
        "data_publicacao": dia,
        "data_hora_publicacao": instante,
        "titulo": clean_html(item["title"]["rendered"]),
        "resumo": clean_html(item["excerpt"]["rendered"]) or None,
        "texto": html_para_texto(item["content"]["rendered"]) or None,
        "url": item["link"],
    }


def tabela_de_noticias(respostas: list[dict[str, Any]]) -> pd.DataFrame:
    """Uma linha por notícia, na ordem das páginas."""
    return tabela([_noticia(item) for dados in respostas for item in RESPOSTA.lista(dados) or []], COLUNAS_NOTICIAS)


def filtrar_pelo_termo(noticias: pd.DataFrame, termo: str) -> pd.DataFrame:
    """As notícias com as palavras de ``termo`` seguidas, no título, no resumo ou no texto."""
    procurado = f" {palavras(termo)} "
    achadas = [
        any(procurado in f" {palavras(campo)} " for campo in campos if isinstance(campo, str))
        for campos in zip(noticias["titulo"], noticias["resumo"], noticias["texto"], strict=True)
    ]
    return noticias[pd.Series(achadas, index=noticias.index, dtype=bool)].reset_index(drop=True)
