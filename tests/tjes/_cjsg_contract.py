"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import query_param_matcher

from tests._helpers import load_sample

BASE = "https://sistemas.tjes.jus.br/consulta-jurisprudencia/api/search"

#: Decisões por página nos samples; o padrão do raspador é maior, e a busca que os usa tem de pedir este.
TAMANHO_DOS_SAMPLES = 20


def _clausula(campo: str, *nomes: str) -> str:
    """O filtro na ``q``: cada nome com e sem espaço nas pontas, fora da nota de relevância."""
    formas = " OR ".join(f'"{nome}" OR "{nome} " OR " {nome}" OR " {nome} "' for nome in nomes)
    return f"{campo}:({formas})^=0"


def _params(  # noqa: PLR0913 - assinatura de um parâmetro por campo do payload
    pesquisa: str,
    pagina: int,
    *,
    core: str = "pje2g",
    tamanho_pagina: int = TAMANHO_DOS_SAMPLES,
    busca_exata: bool = False,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    relator: str | None = None,
    orgao_julgador: str | None = None,
    classe: str | None = None,
    jurisdicao: str | None = None,
    comarca: str | None = None,
    assunto: str | None = None,
    ordenacao: str | None = None,
) -> dict:
    # Ver ``tjes.download._q``.
    filtros = {
        "magistrado": relator,
        "orgao_julgador": orgao_julgador,
        "classe_judicial": classe,
        "lista_assunto": assunto,
        "jurisdicao": jurisdicao,
        "comarca": comarca,
    }
    clausulas = [_clausula(campo, v) for campo, v in filtros.items() if v]
    if not pesquisa:
        q = " AND ".join(clausulas) or "*"
    else:
        termo = f'"{pesquisa}"' if busca_exata else pesquisa
        if clausulas or data_inicio or data_fim:
            termo = f"({termo})"
        q = " AND ".join([termo, *clausulas])
    params = {
        "core": core,
        "q": q,
        "page": str(pagina),
        "per_page": str(tamanho_pagina),
    }
    if data_inicio:
        params["dataIni"] = data_inicio
    if data_fim:
        params["dataFim"] = data_fim
    if ordenacao:
        params["sort"] = ordenacao
    return params


def _add_page(pesquisa: str, pagina: int, sample_path: str, **kwargs) -> None:
    responses.add(
        responses.GET,
        BASE,
        body=load_sample("tjes", sample_path),
        status=200,
        content_type="application/json",
        match=[query_param_matcher(_params(pesquisa, pagina, **kwargs))],
    )
