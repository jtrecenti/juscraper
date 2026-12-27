"""O que os contratos do ``cposg`` e do ``vinculos`` usam das páginas de 2º grau do TJAC, TJAL, TJAM, TJCE e TJMS."""
from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import responses
from responses.matchers import query_param_matcher

from juscraper.courts._esaj.cposg import EsajCposgScraper
from tests._helpers import caminho_do_sample, classe_da_sigla, load_sample_bytes, registrar_paginas_do_cposg
from tests.fixtures.capture import tjac, tjal, tjam, tjce, tjms

_HTML = "text/html;charset=UTF-8"


class Processo(NamedTuple):
    """Um processo gravado: o número da busca e a pasta das páginas, em ``tests/<sigla>/samples/``."""

    cnj: str
    pasta: str


def _de_acordao(modulo, cenario: str) -> Processo:
    """O ``cenario`` do ``ACORDAO_CASOS`` da captura, que gravou as páginas para o download do acórdão."""
    return Processo(next(c.cnj for c in modulo.ACORDAO_CASOS if c.cenario == cenario), f"acordao/{cenario}")


#: Um processo com recurso em cada tribunal.
PROCESSOS = {
    "tjac": _de_acordao(tjac, "monocratica_e_acordao"),
    "tjal": Processo(tjal.CPOSG_CNJ, "cposg"),
    "tjam": _de_acordao(tjam, "modal_incidentes"),
    "tjce": Processo(tjce.CPOSG_CNJ, "cposg"),
    "tjms": Processo(tjms.CPOSG_CNJ, "cposg"),
}


def url_cposg(sigla: str) -> str:
    """``BASE_URL`` mais a rota do ``cposg``."""
    classe: type[EsajCposgScraper] = classe_da_sigla(sigla)
    return f"{classe.BASE_URL}{classe.CPOSG_PATH}"


def pasta_do_cposg(sigla: str) -> Path:
    """A pasta das páginas do processo de :data:`PROCESSOS`."""
    return caminho_do_sample(sigla, PROCESSOS[sigla].pasta)


def registrar_cposg(sigla: str) -> str:
    """Registra as páginas do processo de :data:`PROCESSOS` e devolve o número dele."""
    cnj = PROCESSOS[sigla].cnj
    registrar_paginas_do_cposg(pasta_do_cposg(sigla), url_cposg(sigla), cnj)
    return cnj


def registrar_sem_cposg(sigla: str, cnj: str) -> None:
    """O ``search.do`` de ``cnj`` dizendo que não há informações disponíveis, em qualquer tribunal eSAJ."""
    de_acordao = sigla in ("tjac", "tjam")
    sample = "acordao/sem_informacoes/search.html" if de_acordao else "cposg/search_sem_informacoes.html"
    responses.add(
        responses.GET, f"{url_cposg(sigla)}search.do", body=load_sample_bytes(sigla, sample), content_type=_HTML,
        match=[query_param_matcher({"dePesquisaNuUnificado": cnj}, strict_match=False)],
    )
