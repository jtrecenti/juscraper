"""Baixa a pesquisa de jurisprudência do TJES no Solr da consulta pública.

A busca é um ``GET`` em :data:`BASE_URL`/``search``, com ``core`` (a base), ``q``, ``page``
(1-based), ``per_page`` e, quando há, ``dataIni``/``dataFim`` (``AAAA-MM-DD``) e ``sort``. A
resposta é JSON: ``total``, ``total_pages``, a lista ``docs`` e as contagens por nome de cada
campo (``facets``, de até 100 nomes por campo). Por trás está um Solr; na frente, um WAF. A lista
de nomes que o formulário oferece vem de ``/facets?core=<core>``. O Solr às vezes devolve o corpo
vazio com HTTP 200, que é pedido de novo.

Cada core é uma base, com os mesmos dados sob campos próprios (``schemas.CAMPOS_POR_CORE``;
as colunas de saída, em ``parse._CAMPOS_POR_CORE``): ``pje2g`` (``cjsg``, acórdãos),
``pje2g_mono`` (``cjsg``, monocráticas), ``pje1g`` (``cjpg``), ``legado`` (``cjsg``, base antiga
do Tribunal) e ``turma_recursal_legado`` (``cjsg``). Os dois legados guardam o relator
(``nome_desembargador`` e ``nome_juiz``) e, na Turma Recursal, a classe (``classe_processo``) em
outro campo; no campo dos cores novos, o valor vira busca no texto, sem erro. O ``legado`` não
tem classe, assunto nem jurisdição, e a Turma Recursal, assunto e jurisdição. A ordenação de
outro core dá HTTP 500 ou não ordena.
"""
from collections.abc import Mapping
from functools import cache, partial
from typing import Any

from juscraper.common.opcoes import CatalogosLidos, Opcoes
from juscraper.core.corpo_json import exigir_json
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.catalogo import NomesConferidos, conferir_nomes, ler_lista, opcoes_do_portal
from juscraper.utils.pagination import (
    Contagem,
    RespostaJson,
    Retomada,
    baixar_paginas_pedidas,
    paginas_declaradas_json,
)

from ...utils.pagination.laco import OpcoesDoLaco
from .parse import CJPG_CORE, cjsg_parse
from .schemas import CAMPOS_POR_CORE, InputCJPGTJES, InputCJSGTJES, filtro_de_data

BASE_URL = "https://sistemas.tjes.jus.br/consulta-jurisprudencia/api"
#: Quantos nomes, os de mais decisões, ``/facets`` traz de cada campo. Medido em 26/12/2026: a lista menor é completa
#: (as contagens das classes e dos órgãos somam as 254.696 decisões do ``pje2g``), e a deste tamanho foi cortada.
TETO_DE_NOMES = 100
#: O filtro cuja lista ``/facets`` não traz, por core (26/12/2026).
SEM_LISTA = {"turma_recursal_legado": "classe"}

# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("total",), ("docs",), "id")


def _ler_catalogo(request_fn: RequestFn, core: str) -> dict[str, Opcoes[str]]:
    """As listas de opções dos filtros do ``core``, que o portal manda numa resposta só (``/facets``).

    O nome vai sem o espaço das pontas, que :func:`_clausula_do_filtro` cobre.
    """
    dados = exigir_json(request_fn("GET", f"{BASE_URL}/facets", params={"core": core}, perfil="cjsg"), dict)
    listas = {}
    for filtro, campo in CAMPOS_POR_CORE[core].items():
        if filtro in ("jurisdicao_da_instancia", SEM_LISTA.get(core)):
            continue
        # A primeira opção é a "Todos", de valor vazio.
        nomes = [str(opcao["value"]) for opcao in dados.get(campo) or [] if opcao["value"]]
        listas[filtro] = opcoes_do_portal(
            [nome.strip() for nome in nomes],
            rotulo="TJES",
            filtro=filtro,
            onde=f"na lista do formulário para o core {core!r}",
            completa=len(nomes) < TETO_DE_NOMES,
        )
    return listas


def _clausula_do_filtro(campo: str, nomes: list[str]) -> str:
    """Monta ``campo:("V" OR "V " OR " V" OR " V ")^=0``, o filtro escrito na ``q``.

    O índice guarda parte dos nomes com espaço no começo ou no fim
    ("TERCEIRA CÂMARA CÍVEL ", " Remessa Necessária Cível"), e o servidor apara
    o valor do parâmetro antes de compará-lo com o nome exato: esses nomes davam
    zero, com ou sem o espaço. Na ``q``, o nome segue como veio, e as quatro
    formas pegam o nome com e sem espaço nas pontas (o schema já o apara). O ``^=0`` tira o filtro da
    nota de relevância: sem ele, a grafia mais rara do nome subia para o topo
    (20/12/2026, "INCIDENTE DE SUSPEIÇÃO CÍVEL", com 12 de 28 decisões guardadas
    com um espaço no começo, que vinham todas antes das outras). O
    ``filter(...)`` na ``q`` também tiraria o filtro da nota, mas leva 403 do WAF
    (20/12/2026). Cobre um espaço em cada ponta: o nome guardado com dois, ou com
    tabulação ou espaço sem quebra nas pontas, não foi medido. A medição dos nomes
    com espaço (6 dos 12 órgãos do ``legado``; classes e assuntos dos cores PJe)
    vem das facetas, cortadas em 100 nomes: pode haver mais.
    """
    escapados = [nome.replace("\\", "\\\\").replace('"', '\\"') for nome in nomes]
    formas = " OR ".join(f'"{forma}"' for nome in escapados for forma in (nome, f"{nome} ", f" {nome}", f" {nome} "))
    return f"{campo}:({formas})^=0"


def _periodo(inp: InputCJSGTJES | InputCJPGTJES, core: str) -> dict[str, str]:
    """Os parâmetros do único intervalo de datas do TJES, com as pontas informadas da data do ``core``."""
    pontas = (("dataIni", "inicio"), ("dataFim", "fim"))
    data = filtro_de_data(core)
    return {parametro: valor for parametro, lado in pontas if (valor := getattr(inp, f"{data}_{lado}"))}


def _q(inp: InputCJSGTJES | InputCJPGTJES, core: str, nomes: Mapping[str, list[str]]) -> str:
    """Monta a ``q``: o termo, com os filtros do core juntados por AND.

    Só os filtros do core: o schema recusa o que ele não tem. ``nomes`` são os
    de cada filtro como o portal os escreve; o que falta nele vai como em ``inp``.
    """
    pesquisa = inp.pesquisa.strip()
    # A "Busca Exata" do portal põe o termo entre aspas; o ``exact_match=true``
    # que o juscraper mandava zerava qualquer busca (17/12/2026: "dano moral"
    # no pje2g, 1712 sem ele e 0 com ele; entre aspas, 1508).
    # Termo que já traz aspas segue como veio: o usuário escreveu a frase.
    if inp.busca_exata and pesquisa and '"' not in pesquisa:
        pesquisa = f'"{pesquisa}"'
    clausulas = [
        _clausula_do_filtro(campo, nomes.get(filtro, [valor]))
        for filtro, campo in CAMPOS_POR_CORE[core].items()
        if (valor := getattr(inp, filtro))
    ]
    if not pesquisa:
        return " AND ".join(clausulas) or "*"
    # O servidor junta as datas ao termo com AND, sem parênteses, e o Solr lê
    # "dano moral AND x" como "moral E x": em 20/12/2026, "dano moral" no pje2g
    # com as datas de 2024 deu 6.634, e "(dano moral)", 11.415. O termo vai entre
    # parênteses sempre que algo se junta a ele.
    if clausulas or _periodo(inp, core):
        pesquisa = f"({pesquisa})"
    return " AND ".join([pesquisa, *clausulas])


def _build_params(
    inp: InputCJSGTJES | InputCJPGTJES, pagina: int, core: str, nomes: Mapping[str, list[str]]
) -> dict[str, Any]:
    """A query string da busca, na ordem da URL, com a ``pagina`` 1-based e o ``core`` consultado.

    As datas já vêm no formato do backend.
    """
    params = {
        "core": core,
        "q": _q(inp, core, nomes),
        "page": pagina,
        "per_page": inp.tamanho_pagina,
    }
    params |= _periodo(inp, core)
    if inp.ordenacao:
        params["sort"] = inp.ordenacao
    return params


def cjsg_download_manager(
    inp: InputCJSGTJES | InputCJPGTJES,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    catalogos: CatalogosLidos | None = None,
) -> list:
    """Baixa as respostas JSON da pesquisa, do ``cjsg`` ou do ``cjpg``.

    Args:
        inp: Filtros validados da busca.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.
        catalogos: As listas de opções já lidas pela instância do raspador; com ``None``, são lidas nesta busca.

    Raises:
        ValueError: Nome fora da lista de opções do portal, quando ela é completa, antes da busca.

    Returns:
        As respostas JSON, uma por página.
    """
    request_fn = IntervaloEntrePedidos().em_cada(sleep_time, request_fn)  # a lista de opções também espera
    url = f"{BASE_URL}/search"
    core = inp.core if isinstance(inp, InputCJSGTJES) else CJPG_CORE

    @cache
    def _conferido() -> NomesConferidos:
        # A lista é lida no primeiro pedido da busca, e não antes: a retomada completa não pede nada.
        lidas = catalogos or CatalogosLidos()

        def _opcoes_de(filtro: str) -> Opcoes[str]:
            if filtro == SEM_LISTA.get(core):
                return Opcoes([], rotulo="TJES", filtro=filtro, onde="na lista do formulário", completa=False)
            return ler_lista(lidas, core, filtro, lambda: _ler_catalogo(request_fn, core))

        return conferir_nomes(
            {f: getattr(inp, f) for f in CAMPOS_POR_CORE[core] if f != "jurisdicao_da_instancia"},
            _opcoes_de,
            varios=True,
        )

    def _get_page(pagina: int) -> dict:
        params = _build_params(inp, pagina, core, _conferido().nomes)
        # O perfil cjsg exige JSON: o backend Solr do TJES devolve esporadicamente 200 com
        # corpo vazio; _request_with_retry retenta e, persistindo, levanta
        # InvalidJSONResponseError com contexto em vez de JSONDecodeError opaco (#275).
        resp = request_fn("GET", url, params=params, perfil="cjsg")
        return exigir_json(resp, dict)

    def _contagem(first: dict) -> Contagem:
        lida = _RESPOSTA.contagem(
            first,
            resultados_por_pagina=inp.tamanho_pagina,
            totais_links=paginas_declaradas_json(first, "total_pages"),
            tribunal="TJES",
        )
        _conferido().avisar_se_vazia(lida.n_resultados)
        return lida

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
