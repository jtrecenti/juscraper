"""Baixa a pesquisa de jurisprudência do TJDFT na API REST do ``jurisdf``."""
from __future__ import annotations

from typing import TYPE_CHECKING

from juscraper.core.corpo_json import exigir_json
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import Contagem, RespostaJson, Retomada, baixar_paginas_pedidas

from ...utils.pagination.laco import OpcoesDoLaco
from .parse import cjsg_tabela

if TYPE_CHECKING:
    from .schemas import InputCJSGTJDFT

BASE_URL = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("hits", "value"), ("registros",), "uuid")


def _termos_acessorios(inp: InputCJSGTJDFT) -> list[dict]:
    """Os intervalos de data de ``inp``, já em ``%Y-%m-%d``, como ``termosAcessorios``; só os com as duas pontas."""
    termos: list[dict] = []
    if inp.data_julgamento_inicio and inp.data_julgamento_fim:
        termos.append(
            {"campo": "dataJulgamento", "valor": f"entre {inp.data_julgamento_inicio} e {inp.data_julgamento_fim}"}
        )
    if inp.data_publicacao_inicio and inp.data_publicacao_fim:
        termos.append(
            {"campo": "dataPublicacao", "valor": f"entre {inp.data_publicacao_inicio} e {inp.data_publicacao_fim}"}
        )
    return termos


def build_cjsg_payload(inp: InputCJSGTJDFT, pagina: int) -> dict:
    """O corpo JSON da pesquisa, com ``pagina`` 0-based como a API a recebe.

    A API conta as páginas a partir de 0, e ``cjsg_download`` subtrai 1 da
    página 1-based. ``retornaInteiroTeor`` traz o texto dos acórdãos, que sem
    ele vêm só com a ementa e a linha do resultado; em 24/12/2026, a página
    ficava de 1,03 a 2,4 vezes maior (até 2,2 MB nas de 40) e levava até 0,5 s
    a mais, com o mesmo total e os mesmos registros. Compartilhado com o script de captura offline, para que os
    dois sigam o mesmo contrato.
    """
    return {
        "query": inp.pesquisa,
        "termosAcessorios": _termos_acessorios(inp),
        "pagina": pagina,
        "tamanho": inp.tamanho_pagina,
        "sinonimos": inp.sinonimos,
        "espelho": inp.espelho,
        "inteiroTeor": inp.buscar_em == "inteiro_teor",
        "retornaInteiroTeor": True,
        "retornaTotalizacao": True,
    }


def cjsg_download(
    inp: InputCJSGTJDFT,
    *,
    request_fn: RequestFn,
    sleep_time: float,
    base_url: str = BASE_URL,
    retomada: Retomada | None = None,
) -> list[dict]:
    """Baixa os registros da pesquisa de jurisprudência do TJDFT.

    Args:
        inp: Entrada validada de ``cjsg``, com as datas já em ``%Y-%m-%d``.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        base_url: URL do endpoint de pesquisa.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.

    Returns:
        Os registros do JSON da API, na ordem das páginas.
    """
    def _fetch_page(pagina: int) -> dict:
        payload = build_cjsg_payload(inp, pagina - 1)
        resp = request_fn("POST", base_url, json=payload, perfil="cjsg")
        return exigir_json(resp, dict)

    def _contagem(data: dict) -> Contagem:
        return _RESPOSTA.contagem(data, resultados_por_pagina=inp.tamanho_pagina, tribunal="TJDFT")

    pages = baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        _fetch_page,
        _contagem,
        OpcoesDoLaco[dict](
            tribunal="TJDFT",
            ler_parcial=lambda baixadas: cjsg_tabela(_registros(baixadas)),
            sleep_time=sleep_time,
            itens_da_pagina=_RESPOSTA.itens_da_pagina,
            itens="registros",
            retomada=retomada,
        ),
    )
    return _registros(pages)


def _registros(pages: list[dict]) -> list[dict]:
    """Os registros das respostas da API, na ordem das páginas."""
    return [registro for data in pages for registro in data.get("registros", [])]
