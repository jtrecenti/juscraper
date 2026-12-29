"""As respostas da busca de atos do CNJ servidas dos samples."""
from __future__ import annotations

import responses
from responses.matchers import query_param_matcher, query_string_matcher

from juscraper.aggregators.cnj.atos_download import params_da_busca
from juscraper.aggregators.cnj.atos_parse import ATOS_URL, url_do_ato
from juscraper.aggregators.cnj.schemas import InputListarAtosCNJ
from tests._helpers import load_sample


def servir_formulario() -> None:
    responses.get(ATOS_URL, body=load_sample("cnj", "listar_atos/formulario.html"), match=[query_param_matcher({})])


def servir_busca(
    sample: str, pagina: int = 1, *, codigos: dict[str, list[str]] | None = None, **filtros: int | str
) -> None:
    """Serve ``sample`` só à busca de ``filtros`` com todos os campos do formulário, também os vazios."""
    params = params_da_busca(InputListarAtosCNJ.model_validate(filtros), codigos or {}, pagina)
    responses.get(
        ATOS_URL,
        body=load_sample("cnj", f"listar_atos/{sample}"),
        match=[query_string_matcher("&".join(f"{campo}={valor}" for campo, valor in params))],
    )


def servir_ato(id_ato: str) -> None:
    responses.get(url_do_ato(id_ato), body=load_sample("cnj", f"detalhar_atos/{id_ato}.html"))
