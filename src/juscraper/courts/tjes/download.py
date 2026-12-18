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
from .schemas import InputCJPGTJES, InputCJSGTJES

BASE_URL = "https://sistemas.tjes.jus.br/consulta-jurisprudencia/api"

DEFAULT_PER_PAGE = 20


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("total",), ("docs",), "id")

# Filtro do schema -> parâmetro do Solr. Só vai o que o schema do endpoint tem
# (``jurisdicao`` só existe no cjsg, ``comarca`` só no cjpg) e que veio preenchido.
_PARAMETRO_DO_FILTRO = {
    "relator": "magistrado",
    "orgao_julgador": "orgao_julgador",
    "classe": "classe_judicial",
    "jurisdicao": "jurisdicao",
    "comarca": "comarca",
    "assunto": "lista_assunto",
    "ordenacao": "sort",
}
# Os cores legados guardam o relator em outro campo, como no ``getRealFieldName``
# do portal (``assets/ConsultasPublicas-*.js``), e o ``turma_recursal_legado``,
# a classe. Com o campo dos cores novos, o valor virava busca no texto: em
# 18/12/2026, "ADALTO DIAS TRISTÃO" no ``legado`` deu 7 de 50 linhas dele, e
# por ``nome_desembargador``, 50 de 50; "Embargos de Declaração" no
# ``turma_recursal_legado`` deu 34, todos da classe, por ``classe_processo``.
_PARAMETRO_NO_CORE = {
    "legado": {"relator": "nome_desembargador"},
    "turma_recursal_legado": {"relator": "nome_juiz", "classe": "classe_processo"},
}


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
    pesquisa = inp.pesquisa.strip()
    # A "Busca Exata" do portal põe o termo entre aspas; o ``exact_match=true``
    # que o juscraper mandava zerava qualquer busca (17/12/2026: "dano moral"
    # no pje2g, 1712 sem ele e 0 com ele; entre aspas, 1508).
    # Termo que já traz aspas segue como veio: o usuário escreveu a frase.
    if inp.busca_exata and pesquisa and '"' not in pesquisa:
        pesquisa = f'"{pesquisa}"'
    params = {
        "core": core,
        "q": pesquisa or "*",
        "page": pagina,
        "per_page": inp.tamanho_pagina,
    }
    # O TJES só tem um intervalo de datas: dataIni/dataFim, sobre o dt_juntada.
    if inp.data_julgamento_inicio:
        params["dataIni"] = inp.data_julgamento_inicio
    if inp.data_julgamento_fim:
        params["dataFim"] = inp.data_julgamento_fim
    for filtro, parametro in (_PARAMETRO_DO_FILTRO | _PARAMETRO_NO_CORE.get(core, {})).items():
        if valor := getattr(inp, filtro, None):
            params[parametro] = valor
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
