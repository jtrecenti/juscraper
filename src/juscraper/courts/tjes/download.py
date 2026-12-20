"""Downloads raw results from the TJES jurisprudence search."""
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
    formas pegam o nome com e sem espaço nas pontas. O ``^=0`` tira o filtro da
    nota de relevância: sem ele, a grafia mais rara do nome subia para o topo
    (20/12/2026, "INCIDENTE DE SUSPEIÇÃO CÍVEL", com 12 de 28 decisões guardadas
    com um espaço no começo, que vinham todas antes das outras).
    """
    nome = valor.strip().replace("\\", "\\\\").replace('"', '\\"')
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
        if (valor := getattr(inp, filtro)) and valor.strip()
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
    """Monta os parâmetros da query string do endpoint de busca.

    Args:
        inp: Filtros já validados, do cjsg ou do cjpg. As datas de
            julgamento já vêm no formato do backend.
        pagina: Página pedida, 1-based.
        core: Core do Solr consultado (``inp.core`` no cjsg,
            :data:`~juscraper.courts.tjes.parse.CJPG_CORE` no cjpg).

    Returns:
        Os parâmetros, na ordem em que vão para a URL.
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
    """Download raw JSON results from the TJES jurisprudence search.

    Returns a list of raw page responses (each containing ``docs``, ``total``,
    ``page``, ``per_page``, ``total_pages``). HTTP via ``request_fn`` (tipicamente
    ``TJESScraper._request_with_retry`` de ``core.http.HTTPScraper``), que
    centraliza retry exponencial para 429/5xx.

    Args:
        inp: Filtros já validados, do cjsg ou do cjpg. As páginas saem de
            ``inp.paginas_normalizadas`` (``None`` baixa todas), e
            ``inp.tamanho_pagina`` é o número de resultados por página.
        core: Core do Solr consultado (``inp.core`` no cjsg,
            :data:`~juscraper.courts.tjes.parse.CJPG_CORE` no cjpg).
        request_fn: Função HTTP que cuida do retry e do ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da
            primeira; o client passa ``self.sleep_time``.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.

    Returns:
        As respostas JSON brutas, uma por página.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida não traz
            ``total``, ou quando uma página dentro do total vem sem a lista
            ``docs``, sem documento ou com os documentos de outra.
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
        tribunal="TJES",
        ler_parcial=partial(cjsg_parse, core_sem_pagina=core),
        sleep_time=sleep_time,
        itens_da_pagina=_RESPOSTA.itens_da_pagina,
        itens="documentos",
        retomada=retomada,
    )
