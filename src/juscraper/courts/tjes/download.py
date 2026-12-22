"""Baixa a pesquisa de jurisprudência do TJES no Solr da consulta pública."""
from functools import partial
from typing import Any

from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.pagination import (
    Contagem,
    RespostaJson,
    Retomada,
    baixar_paginas_pedidas,
    paginas_declaradas_json,
)

from ...utils.pagination.laco import OpcoesDoLaco
from .parse import cjsg_parse
from .schemas import CAMPOS_POR_CORE, InputCJPGTJES, InputCJSGTJES

BASE_URL = "https://sistemas.tjes.jus.br/consulta-jurisprudencia/api"

DEFAULT_PER_PAGE = 20


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("total",), ("docs",), "id")


def _clausula_do_filtro(campo: str, valor: str) -> str:
    """Monta ``campo:("V" OR "V " OR " V" OR " V ")^=0``, o filtro escrito na ``q``.

    O índice guarda parte dos nomes com espaço no começo ou no fim
    ("TERCEIRA CÂMARA CÍVEL ", " Remessa Necessária Cível"), e o servidor apara
    o valor do parâmetro antes de compará-lo com o nome exato: esses nomes davam
    zero, com ou sem o espaço. Na ``q``, o nome segue como veio, e as quatro
    formas pegam o nome com e sem espaço nas pontas (o schema já o apara). O ``^=0`` tira o filtro da
    nota de relevância: sem ele, a grafia mais rara do nome subia para o topo
    (20/12/2026, "INCIDENTE DE SUSPEIÇÃO CÍVEL", com 12 de 28 decisões guardadas
    com um espaço no começo, que vinham todas antes das outras).
    """
    nome = valor.replace("\\", "\\\\").replace('"', '\\"')
    formas = " OR ".join(f'"{forma}"' for forma in (nome, f"{nome} ", f" {nome}", f" {nome} "))
    return f"{campo}:({formas})^=0"


def _q(inp: InputCJSGTJES | InputCJPGTJES, core: str) -> str:
    """Monta a ``q``: o termo, com os filtros do core juntados por AND.

    Só os filtros do core: o schema recusa o que ele não tem.
    """
    pesquisa = inp.pesquisa.strip()
    # A "Busca Exata" do portal põe o termo entre aspas; o ``exact_match=true``
    # que o juscraper mandava zerava qualquer busca (17/12/2026: "dano moral"
    # no pje2g, 1712 sem ele e 0 com ele; entre aspas, 1508).
    # Termo que já traz aspas segue como veio: o usuário escreveu a frase.
    if inp.busca_exata and pesquisa and '"' not in pesquisa:
        pesquisa = f'"{pesquisa}"'
    clausulas = [
        _clausula_do_filtro(campo, valor)
        for filtro, campo in CAMPOS_POR_CORE[core].items()
        if (valor := getattr(inp, filtro))
    ]
    if not pesquisa:
        return " AND ".join(clausulas) or "*"
    # O servidor junta as datas ao termo com AND, sem parênteses, e o Solr lê
    # "dano moral AND x" como "moral E x": em 20/12/2026, "dano moral" no pje2g
    # com as datas de 2024 deu 6.634, e "(dano moral)", 11.415. O termo vai entre
    # parênteses sempre que algo se junta a ele.
    if clausulas or inp.data_julgamento_inicio or inp.data_julgamento_fim:
        pesquisa = f"({pesquisa})"
    return " AND ".join([pesquisa, *clausulas])


def _build_params(inp: InputCJSGTJES | InputCJPGTJES, pagina: int, core: str) -> dict[str, Any]:
    """A query string da busca, na ordem da URL, com a ``pagina`` 1-based e o ``core`` consultado.

    As datas de julgamento já vêm no formato do backend.
    """
    params = {
        "core": core,
        "q": _q(inp, core),
        "page": pagina,
        "per_page": inp.tamanho_pagina,
    }
    # O TJES só tem um intervalo de datas: dataIni/dataFim, sobre o dt_juntada.
    if inp.data_julgamento_inicio:
        params["dataIni"] = inp.data_julgamento_inicio
    if inp.data_julgamento_fim:
        params["dataFim"] = inp.data_julgamento_fim
    if inp.ordenacao:
        params["sort"] = inp.ordenacao
    return params


def cjsg_download(
    inp: InputCJSGTJES | InputCJPGTJES,
    *,
    core: str,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Baixa as respostas JSON da pesquisa, do ``cjsg`` ou do ``cjpg``.

    Args:
        inp: Filtros validados da busca.
        core: Core do Solr: ``inp.core`` no cjsg,
            :data:`~juscraper.courts.tjes.parse.CJPG_CORE` no cjpg.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.

    Returns:
        As respostas JSON, uma por página.
    """
    url = f"{BASE_URL}/search"

    def _get_page(pagina: int) -> dict:
        params = _build_params(inp, pagina, core)
        # O perfil cjsg exige JSON: o backend Solr do TJES devolve esporadicamente 200 com
        # corpo vazio; _request_with_retry retenta e, persistindo, levanta
        # InvalidJSONResponseError com contexto em vez de JSONDecodeError opaco (#275).
        resp = request_fn("GET", url, params=params, perfil="cjsg")
        return exigir_json(resp, dict)

    def _contagem(first: dict) -> Contagem:
        return _RESPOSTA.contagem(
            first,
            resultados_por_pagina=inp.tamanho_pagina,
            totais_links=paginas_declaradas_json(first, "total_pages"),
            tribunal="TJES",
        )

    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        _get_page,
        _contagem,
        OpcoesDoLaco(
            tribunal="TJES",
            ler_parcial=partial(cjsg_parse, core_sem_pagina=core),
            sleep_time=sleep_time,
            itens_da_pagina=_RESPOSTA.itens_da_pagina,
            itens="documentos",
            retomada=retomada,
        ),
    )
