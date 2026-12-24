"""Mocks do ``cjsg`` do eSAJ, com os samples de cada tribunal.

A busca é o POST de ``resultadoCompleta.do``, seguido de um GET de
``trocaDePagina.do`` por página. O TJSP manda outro corpo no POST, que fica
em ``tests/tjsp/test_cjsg_contract.py``; o GET é o mesmo.
"""
from typing import Any

import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher

from tests._helpers import load_sample_bytes
from tests.fixtures.capture._util import make_esaj_body

BASES = {
    "tjac": "https://esaj.tjac.jus.br/cjsg",
    "tjal": "https://www2.tjal.jus.br/cjsg",
    "tjam": "https://consultasaj.tjam.jus.br/cjsg",
    "tjce": "https://esaj.tjce.jus.br/cjsg",
    "tjms": "https://esaj.tjms.jus.br/cjsg",
    "tjsp": "https://esaj.tjsp.jus.br/cjsg",
}
COLUNAS = {"processo", "cd_acordao", "cd_foro", "ementa"}


def add_post(sigla: str, pesquisa: str, tipo_decisao: str = "acordao", **filtros: Any) -> None:
    """POST da busca, com o corpo exato dos eSAJ que não o TJSP; responde o ``post_initial.html`` do tribunal."""
    responses.add(
        responses.POST,
        f"{BASES[sigla]}/resultadoCompleta.do",
        body=load_sample_bytes(sigla, "cjsg/post_initial.html"),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[urlencoded_params_matcher(
            make_esaj_body(pesquisa, tipo_decisao=tipo_decisao, **filtros), allow_blank=True,
        )],
    )


def add_get(
    sigla: str, pagina: int, sample_path: str | None, tipo_decisao: str = "acordao", *, body: str | None = None
) -> None:
    """GET da página ``pagina`` (``A`` de acórdãos, ``D`` de monocráticas); ``body`` troca o sample."""
    tipo = "A" if tipo_decisao == "acordao" else "D"
    responses.add(
        responses.GET,
        f"{BASES[sigla]}/trocaDePagina.do",
        body=body if sample_path is None else load_sample_bytes(sigla, sample_path),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[query_param_matcher({"tipoDeDecisao": tipo, "pagina": str(pagina)})],
    )
