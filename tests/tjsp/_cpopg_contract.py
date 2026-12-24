"""O que outros testes usam de ``test_cpopg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import query_param_matcher

from tests._helpers import load_sample_bytes

ESAJ = "https://esaj.tjsp.jus.br"

CNJ = "1000149-71.2024.8.26.0346"

# Número sem processo no TJSP; a busca responde "Não existem informações
# disponíveis para os parâmetros informados." (captura de 15/11/2026).
CNJ_INEXISTENTE = "0000001-12.2024.8.26.0100"


def _registrar_busca_por_cnj(cnj, **resposta):
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/search.do",
        match=[query_param_matcher({"dadosConsulta.valorConsultaNuUnificado": cnj}, strict_match=False)],
        **resposta,
    )


def registrar_sem_informacoes(cnj):
    """A busca de ``cnj`` respondendo que não há processo com o número (``nao_encontrado``)."""
    _registrar_busca_por_cnj(
        cnj,
        body=load_sample_bytes("tjsp", "cpopg/search_sem_informacoes.html"),
        content_type="text/html;charset=UTF-8",
    )


# Cumprimento de sentença com nomes de pessoa física trocados por fictícios.
# A página vem com "Exibir movimentações"; a lista sai em três páginas do
# carregarMovimentacoesAjax.do (5, 5 e 4 linhas), ligadas pelos cursores.
CNJ_INCIDENTE = "0000564-95.2025.8.26.0068"

CD_INCIDENTE = "1W001DU0E0000"

CURSOR_PAGINA_2 = "Ly37POn0CVp5DMEvd-UxaY_2NU4d6snRUMs3hcLnMG0EdZGGdzdjNPqaF1who3O4V5Gz4oZNWEDLN_ZgTQAKiDiLgswAcOEr"

CURSOR_PAGINA_3 = "-P67GCMeMTLX-HZTDWpeIXCZboP_NcGh0DigPh9ITLFHb-k4m9J7GtfS3ENX_xjdtriApOPL6TUKA4OYJWVULf64xhjw9AI"

URL_MOVIMENTACOES = f"{ESAJ}/cpopg/carregarMovimentacoesAjax.do"


def _registrar_busca_incidente():
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/search.do",
        body=load_sample_bytes("tjsp", "cpopg/show_incidente.html"),
        status=200,
        content_type="text/html;charset=UTF-8",
        match=[
            query_param_matcher(
                {
                    "conversationId": "",
                    "cbPesquisa": "NUMPROC",
                    "numeroDigitoAnoUnificado": "0000564-95.2025",
                    "foroNumeroUnificado": "0068",
                    "dadosConsulta.valorConsultaNuUnificado": CNJ_INCIDENTE,
                    "dadosConsulta.valorConsulta": "",
                    "dadosConsulta.tipoNuProcesso": "UNIFICADO",
                }
            )
        ],
    )


def _registrar_pagina_movimentacoes(pagina, cursor=None, body=None):
    parametros = {"processo.codigo": CD_INCIDENTE, **({"cursor": cursor} if cursor else {})}
    responses.add(
        responses.GET,
        URL_MOVIMENTACOES,
        body=body if body is not None else load_sample_bytes("tjsp", f"cpopg/movimentacoes_pagina_{pagina}.html"),
        status=200,
        content_type="text/html;charset=UTF-8",
        match=[query_param_matcher(parametros)],
    )
