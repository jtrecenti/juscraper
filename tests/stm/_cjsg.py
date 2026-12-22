"""Registro das páginas do cjsg do STM, comum aos contratos do cjsg e dos modais."""
import responses
from responses.matchers import query_param_matcher

from juscraper.courts.stm.download import BASE_URL, build_cjsg_params
from tests._helpers import load_sample


def add_page(
    pesquisa: str | None = None,
    pagina: int = 1,
    sample: str = "single_page.html",
    buscar_em: str = "ementa",
    *,
    status: int = 200,
    **filtros,
) -> None:
    """Responde ao GET da busca com ``cjsg/<sample>``; com ``pesquisa``, só à query string dela."""
    params = None if pesquisa is None else build_cjsg_params(pesquisa, pagina, buscar_em, **filtros)
    responses.add(
        responses.GET,
        BASE_URL,
        status=status,
        body=load_sample("stm", f"cjsg/{sample}") if status == 200 else "",
        content_type="text/html; charset=UTF-8",
        match=[] if params is None else [query_param_matcher(params)],
    )
