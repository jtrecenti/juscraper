"""Baixa a pesquisa de jurisprudência do TJSC, no eproc."""
from __future__ import annotations

from datetime import date

from juscraper.core.http import RequestFn
from juscraper.courts._eproc.busca import PortalDoEproc, campos_comuns
from juscraper.utils.pagination import Retomada

from .parse import cjsg_parse_manager
from .schemas import TIPOS_DOCUMENTO, InputCJSGTJSC

# Host novo; o antigo, eproc1g.tjsc.jus.br/eproc, redireciona para cá (#495).
CONTROLADOR_URL = "https://eprocwebcon.tjsc.jus.br/consulta1g/externo_controlador.php"
# O formulário oferece até 100 por página (``selTamanhoPagina``), e o servidor aceita mais. Medido em 30/12/2026, no
# inteiro teor, a busca mais pesada: 500 documentos vieram em 14 a 26 s, com 17 a 25,5 MB; 250, em 7 a 9 s, com 10 a
# 14 MB; e 100, em 6 s, com 5 MB. Quase todo o tempo é a espera pela resposta. Com 500, a janela de até 500 vem num
# pedido só, em que a ordem instável dos empates de data não perde nem repete documento; com 250, viria em dois. O campo
# ``numResultadosPorPagina`` o portal ignora.
RESULTS_PER_PAGE = 500
# Acima disto, a busca inteira se divide por data de julgamento, e cada janela cabe numa página: o portal não corta a
# busca (a página 468 de "dano moral" veio cheia, em 30/12/2026), mas a decisão que troca de página obrigaria a
# repassar a busca toda. Simulação de 30/12/2026, com três distribuições das 234 mil decisões desse termo por ano e
# troca de ordem em 30% das viradas de página dentro de um dia (2 das 7 medidas entre 10 e 21/03/2025): de 920 a 1.090
# pedidos com janelas de até 500, contra 2.345 sem dividir. Entre 500 e 1.000 decisões, dividir custa 1 ou 2 pedidos a
# mais, ou uns 7 se todas são dos últimos anos e a busca não tem data inicial.
LIMITE_DA_JANELA = 500
# Início das janelas. As decisões de antes (uma dúzia por década, mais as gravadas em 01/01/1900) e as sem data de
# julgamento, que nenhum filtro de data alcança (95 das 234.289 de "dano moral"; 340.772 das 3.966.815 de "direito" no
# inteiro teor), estão nas últimas páginas da busca, e saem de lá.
PISO_DATA_JULGAMENTO = date(1990, 1, 1)
# Passadas extras de cada janela. A única ordem é a da data, "mais recentes" ou "mais antigos", e as decisões do mesmo
# dia empatam: em 25/12/2026, "dano moral" julgado em 11/03/2025 (171 documentos, 10 por página) trouxe 51 distintos nas
# 60 primeiras linhas. Com 500 por página, só o dia com mais de 500 documentos ainda se repassa. Como no TJBA e no TSE,
# duas passadas seguidas sem documento novo encerram o repasse antes do máximo.
REPASSADAS = 4
#: ``buscar_em`` -> valor de ``rdoCampo`` no formulário do portal.
RDO_CAMPO = {"ementa": "E", "inteiro_teor": "I"}


def build_cjsg_form_body(inp: InputCJSGTJSC, page: int = 1) -> dict:
    """Monta o corpo do formulário da busca; o filtro ausente vai vazio, e a lista de tipos não vai.

    Args:
        inp: Entrada validada, com as datas já em ``DD/MM/AAAA``.
        page: Página pedida (``hdnPaginaAtual``), 1-based.
    """
    corpo: dict[str, str | list[str]] = {
        **campos_comuns(inp, page, RESULTS_PER_PAGE),
        "rdoCampo": RDO_CAMPO[inp.buscar_em],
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
    portal = PortalDoEproc(
        tribunal="TJSC",
        controlador=CONTROLADOR_URL,
        por_pagina=RESULTS_PER_PAGE,
        limite_da_janela=LIMITE_DA_JANELA,
        piso=PISO_DATA_JULGAMENTO,
        repassadas=REPASSADAS,
        parse=cjsg_parse_manager,
    )
    return portal.baixar(
        inp, build_cjsg_form_body, request_fn=request_fn, sleep_time=sleep_time, retomada=retomada,
    )
