"""Baixa a pesquisa de jurisprudência do TJSC, no eproc."""
from __future__ import annotations

from datetime import date

from juscraper.common.datas import to_br_date
from juscraper.core.http import RequestFn
from juscraper.courts._eproc.busca import PERFIL_BUSCA, PortalDoEproc
from juscraper.utils.pagination import Retomada

from .parse import cjsg_parse_manager
from .schemas import TIPOS_DOCUMENTO, InputCJSGTJSC

# Host novo; o antigo, eproc1g.tjsc.jus.br/eproc, redireciona para cá (#495).
CONTROLADOR_URL = "https://eprocwebcon.tjsc.jus.br/consulta1g/externo_controlador.php"
# O maior ``selTamanhoPagina`` do formulário (10, 25, 50 ou 100). Medido em 26/12/2026: 100 documentos do inteiro teor
# vieram em 3,4 s, com 5,5 MB. O campo ``numResultadosPorPagina``, que ia no lugar deste, o portal ignora.
RESULTS_PER_PAGE = 100
# Acima disto, a busca inteira se divide por data de julgamento, para o repasse pedir de novo só a janela com falta: o
# portal não corta a busca (a página 2.343 de "dano moral" veio, em 26/12/2026). Simulação de 26/12/2026, com as
# decisões por ano desse termo e troca de ordem em 30% das viradas de página dentro de um dia (2 das 7 medidas entre 10
# e 21/03/2025): as 234 mil saem com 11.700 pedidos sem dividir, 4.700 com janelas de até 500, 4.700 com 300 e 5.600
# com 1.000. Entre 500 e 1.000 decisões espalhadas por décadas, dividir custa uns 4 pedidos a mais, ou de 8 a 13 se
# todas são dos últimos anos e a busca não tem data inicial; em duas semanas ou um mês, com data, poupa de 4 a 15.
LIMITE_DA_JANELA = 500
# Início das janelas. As decisões de antes (uma dúzia por década, mais as gravadas em 01/01/1900) e as sem data de
# julgamento, que nenhum filtro de data alcança (95 das 234.289 de "dano moral"; 340.772 das 3.966.815 de "direito" no
# inteiro teor), estão nas últimas páginas da busca, e saem de lá.
PISO_DATA_JULGAMENTO = date(1990, 1, 1)
# Passadas extras de cada janela. A única ordem é a da data, "mais recentes" ou "mais antigos", e as decisões do mesmo
# dia empatam: em 25/12/2026, "dano moral" julgado em 11/03/2025 (171 documentos, 10 por página) trouxe 51 distintos nas
# 60 primeiras linhas; com 100 por página, em 26/12/2026, os 171. Como no TJBA e no TSE, duas passadas seguidas sem
# documento novo encerram o repasse antes do máximo.
REPASSADAS = 4
#: Perfil HTTP da busca, declarado em ``TJSCScraper.perfis_http``.
PERFIL_CJSG = PERFIL_BUSCA
#: ``buscar_em`` -> valor de ``rdoCampo`` no formulário do portal.
RDO_CAMPO = {"ementa": "E", "inteiro_teor": "I"}


def build_cjsg_form_body(inp: InputCJSGTJSC, page: int = 1) -> dict:
    """Monta o corpo do formulário da busca; o filtro ausente vai vazio, e a lista de tipos não vai.

    Args:
        inp: Entrada validada, com as datas já em ``DD/MM/AAAA``. A data de
            julgamento vai nos campos ``dtDecisao*``.
        page: Página pedida (``hdnPaginaAtual``), 1-based.
    """
    corpo: dict[str, str | list[str]] = {
        "txtPesquisa": inp.pesquisa,
        "rdoCampo": RDO_CAMPO[inp.buscar_em],
        "txtProcesso": inp.processo or "",
        "dtDecisaoInicio": inp.data_julgamento_inicio or "",
        "dtDecisaoFim": inp.data_julgamento_fim or "",
        "dtPublicacaoInicio": inp.data_publicacao_inicio or "",
        "dtPublicacaoFim": inp.data_publicacao_fim or "",
        "hdnPaginaAtual": str(page),
        "selTamanhoPagina": str(RESULTS_PER_PAGE),
    }
    if inp.tipos:
        corpo["selTipoDocumento[]"] = [TIPOS_DOCUMENTO[tipo] for tipo in inp.tipos]
    return corpo


def cjsg_download_manager(
    inp: InputCJSGTJSC,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Baixa as páginas pedidas, uma string HTML por página; ver :meth:`.PortalDoEproc.baixar`.

    Args:
        inp: Entrada validada da busca, com as páginas pedidas.
        request_fn: Função HTTP com retentativa e ``raise_for_status``.
        sleep_time: Pausa, em segundos, entre páginas.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.
    """
    def _corpo(inicio: str | None, fim: str | None, pagina: int) -> dict:
        janela = {"data_julgamento_inicio": to_br_date(inicio), "data_julgamento_fim": to_br_date(fim)}
        return build_cjsg_form_body(inp.model_copy(update=janela), page=pagina)

    portal = PortalDoEproc(
        tribunal="TJSC",
        controlador=CONTROLADOR_URL,
        por_pagina=RESULTS_PER_PAGE,
        limite_da_janela=LIMITE_DA_JANELA,
        piso=PISO_DATA_JULGAMENTO,
        repassadas=REPASSADAS,
        parse=cjsg_parse_manager,
    )
    return portal.baixar(inp, _corpo, request_fn=request_fn, sleep_time=sleep_time, retomada=retomada)
