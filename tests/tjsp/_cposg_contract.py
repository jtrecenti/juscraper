"""O que outros testes usam de ``test_cposg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import query_param_matcher

from juscraper.courts._esaj.processo import parse_cursor
from tests._helpers import load_sample, load_sample_bytes

ESAJ = "https://esaj.tjsp.jus.br"

CNJ = "1000149-71.2024.8.26.0346"

# Ordem pública das colunas do cposg HTML. A lista é literal de propósito: se o
# teste importasse a constante do módulo testado, uma reordenação dela passaria.
CPOSG_COLUNAS_ORDENADAS = [
    "id_cnj",
    "id_original",
    "processo",
    "status",
    "classe",
    "assunto",
    "secao",
    "orgao_julgador",
    "area",
    "relator",
    "valor_da_acao",
    "origem",
    "volume_apenso",
    "movimentacoes",
    "partes",
    "historico",
    "decisoes",
    "composicao",
    "primeira_inst",
    "motivo_falha",
]

CD_PROCESSO = "RI008L7SC0000"

PAGINAS_MOVIMENTACOES = 5


def _registrar_busca():
    """``open.do`` e ``search.do`` gravados; a busca devolve a página do processo."""
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/open.do",
        body=load_sample_bytes("tjsp", "cposg/open.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher({"gateway": "true"})],
    )
    search_params = {
        "conversationId": "",
        "paginaConsulta": "1",
        "localPesquisa.cdLocal": "-1",
        "cbPesquisa": "NUMPROC",
        "tipoNuProcesso": "UNIFICADO",
        "numeroDigitoAnoUnificado": "1000149-71.2024",
        "foroNumeroUnificado": "0346",
        "dePesquisaNuUnificado": CNJ,
        "dePesquisa": "",
        "uuidCaptcha": "",
        "pbEnviar": "Pesquisar",
    }
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=load_sample_bytes("tjsp", "cposg/search_listagem.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(search_params)],
    )


def _registrar_movimentacoes():
    """Páginas gravadas do ``carregarMovimentacoesAjax.do``; a ``n`` casa com o cursor da ``n - 1``."""
    params = {"cdProcesso": CD_PROCESSO}
    for numero in range(1, PAGINAS_MOVIMENTACOES + 1):
        corpo = load_sample("tjsp", f"cposg/movimentacoes_pagina_{numero}.html")
        responses.add(
            responses.GET,
            f"{ESAJ}/cposg/carregarMovimentacoesAjax.do",
            body=corpo,
            status=200,
            content_type="text/html;charset=UTF-8",
            match=[query_param_matcher(params)],
        )
        params = {"cdProcesso": CD_PROCESSO, "cursor": parse_cursor(corpo) or ""}


CNJ_SEM_INFORMACOES = "0003941-71.2024.8.26.0048"


def _registrar_busca_sem_informacoes():
    """``search.do`` do número que o 2º grau não tem: "Não existem informações disponíveis"."""
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=load_sample_bytes("tjsp", "cposg/search_sem_informacoes.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher({"dePesquisaNuUnificado": CNJ_SEM_INFORMACOES}, strict_match=False)],
    )


def registrar_busca_do_cposg(cnj: str, corpo: str | bytes) -> None:
    """A página inicial e o ``search.do`` de ``cnj`` no 2º grau respondendo com ``corpo``."""
    responses.add(responses.GET, f"{ESAJ}/cposg/open.do", body="", status=200)
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=corpo,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher({"dePesquisaNuUnificado": cnj}, strict_match=False)],
    )
