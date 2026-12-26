"""O que outros testes usam de ``test_cjsg_samples_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

import pandas as pd
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjrn.download import BASE_URL as TJRN_URL
from juscraper.courts.tjrn.download import build_cjsg_payload as payload_tjrn
from juscraper.courts.tjrn.schemas import InputCJSGTJRN
from tests._esaj import cjsg as esaj
from tests._helpers import load_sample
from tests.tjba._cjsg_contract import TAMANHO_DOS_SAMPLES as TAMANHO_TJBA
from tests.tjba._cjsg_contract import _add_page as pagina_tjba
from tests.tjdft._cjsg_contract import CJSG_MIN_COLUMNS as COLUNAS_TJDFT
from tests.tjdft._cjsg_contract import TAMANHO_DOS_SAMPLES as TAMANHO_TJDFT
from tests.tjdft._cjsg_contract import _add_page as pagina_tjdft
from tests.tjes._cjsg_contract import TAMANHO_DOS_SAMPLES as TAMANHO_TJES
from tests.tjes._cjsg_contract import _add_page as pagina_tjes
from tests.tjmg._cjsg_contract import _add_search as busca_tjmg
from tests.tjmg._helpers import TAMANHO_DOS_SAMPLES as TAMANHO_TJMG
from tests.tjmg._helpers import add_sessao
from tests.tjpa._cjsg_contract import _add_page as pagina_tjpa
from tests.tjpb._cjsg_contract import _add_post as pagina_tjpb
from tests.tjpb._helpers import add_get_classes
from tests.tjpi._cjsg_contract import CJSG_MIN_COLUMNS as COLUNAS_TJPI
from tests.tjpi._cjsg_contract import _add_page as pagina_tjpi
from tests.tjpr._cjsg_contract import CJSG_MIN_COLUMNS as COLUNAS_TJPR
from tests.tjpr._helpers import add_ementa_completa, add_home, add_search_page
from tests.tjrj._cjsg import add_form_get, add_form_post, add_xhr
from tests.tjro._cjsg_contract import _add_page as pagina_tjro
from tests.tjrs._cjsg_contract import _add_page as pagina_tjrs
from tests.tjsc._cjsg_contract import _add_page as pagina_tjsc
from tests.tjsp._cjsg_contract import _add_post as post_tjsp
from tests.tjto._cjsg_contract import _add_post as post_tjto

Registro = Callable[..., Any]


def _nada(_pesquisa: str) -> None:
    """Portal sem pedido antes da primeira página."""


@dataclass(frozen=True)
class Portal:
    """O que os cenários precisam de um portal.

    ``pagina(pesquisa, numero, sample)`` registra a página ``numero`` da busca,
    com ``sample`` (``cjsg/<nome>.<extensao>``) no corpo; ``inicio(pesquisa)``,
    o que vem antes dela (sessão, formulário). ``linhas`` são as do cenário de
    duas páginas e as do de página única, buscado com ``unica``. ``pausas``
    conta as da busca de duas páginas; ``argumentos`` vai ao ``cjsg`` (a
    janela de anos e a instância do TJRJ, o tamanho de página dos samples do TJBA, do TJDFT
    e do TJES).
    """

    pagina: Registro
    colunas: set[str]
    linhas: tuple[int, int]
    unica: str = "mandado de seguranca"
    inicio: Registro = _nada
    extensao: str = "json"
    argumentos: dict[str, Any] = field(default_factory=dict)
    pausas: int = 1


def _esaj(sigla: str, linhas: tuple[int, int], inicio: Registro | None = None) -> Portal:
    """Portal eSAJ: uma pausa entre o POST da busca e a página 1, outra antes da página 2."""
    return Portal(
        lambda _pesquisa, numero, sample: esaj.add_get(sigla, numero, sample),
        esaj.COLUNAS,
        linhas,
        unica="usucapiao extraordinario predio rural familia",
        inicio=inicio or partial(esaj.add_post, sigla),
        extensao="html",
        pausas=2,
    )


def _pagina_tjrn(pesquisa: str, numero: int, sample: str) -> None:
    responses.add(
        responses.POST,
        TJRN_URL,
        body=load_sample("tjrn", sample),
        content_type="application/json",
        match=[json_params_matcher(payload_tjrn(InputCJSGTJRN(pesquisa=pesquisa), page=numero))],
    )


def _inicio_tjmg(_pesquisa: str) -> None:
    add_sessao()


def _inicio_tjpr(_pesquisa: str) -> None:
    add_home()
    add_ementa_completa()


def _inicio_tjrj(pesquisa: str) -> None:
    add_form_get()
    add_form_post(pesquisa, ano_inicio="2024", ano_fim="2024")


def _pagina_tjrj(_pesquisa: str, numero: int, sample: str) -> None:
    """O TJRJ gravou os samples com o prefixo ``xhr_`` (``xhr_page_01.json``)."""
    add_xhr(numero - 1, "xhr_" + sample.removeprefix("cjsg/").removeprefix("results_normal_"))


PORTAIS: dict[str, Portal] = {
    "tjac": _esaj("tjac", (40, 3)),
    "tjal": _esaj("tjal", (40, 7)),
    "tjam": _esaj("tjam", (20, 1)),
    "tjce": _esaj("tjce", (40, 16)),
    "tjms": _esaj("tjms", (200, 2)),
    "tjsp": _esaj("tjsp", (40, 20), inicio=post_tjsp),
    "tjba": Portal(
        lambda pesquisa, numero, sample: pagina_tjba(
            pesquisa, numero - 1, sample, tamanho_pagina=TAMANHO_TJBA
        ),
        {"processo", "relator", "orgao_julgador", "classe", "data_publicacao", "ementa"},
        (20, 10),
        unica="consumidor",
        argumentos={"tamanho_pagina": TAMANHO_TJBA},
    ),
    "tjdft": Portal(
        pagina_tjdft,
        COLUNAS_TJDFT,
        (20, 10),
        argumentos={"tamanho_pagina": TAMANHO_TJDFT},
    ),
    "tjes": Portal(
        pagina_tjes,
        {"processo", "ementa", "relator", "orgao_julgador", "classe", "assunto", "dt_juntada"},
        (40, 20),
        argumentos={"tamanho_pagina": TAMANHO_TJES},
    ),
    "tjmg": Portal(
        lambda _pesquisa, numero, sample: busca_tjmg(sample, {"numeroRegistro": str(10 * numero - 9)}),
        {"processo", "relator", "data_julgamento", "data_publicacao", "ementa"},
        (20, 10),
        unica="homicidio qualificado dolo eventual",
        inicio=_inicio_tjmg,
        argumentos={"tamanho_pagina": TAMANHO_TJMG},
        extensao="html",
    ),
    "tjpa": Portal(
        pagina_tjpa,
        {
            "processo",
            "tipo",
            "classe",
            "assunto",
            "relator",
            "orgao_julgador_colegiado",
            "data_julgamento",
            "data_publicacao",
            "ementa",
        },
        (200, 100),
    ),
    "tjpb": Portal(
        lambda pesquisa, numero, sample: pagina_tjpb(pesquisa, page=numero, sample_path=sample),
        {"processo", "ementa", "data_julgamento"},
        (20, 5),
        unica="usucapiao extraordinario imovel rural",
        inicio=lambda _pesquisa: add_get_classes(),
        pausas=2,  # a primeira, depois do GET da lista de classes, que dá o token
    ),
    "tjpi": Portal(
        pagina_tjpi,
        COLUNAS_TJPI,
        (50, 5),
        unica="mandado de seguranca usucapiao extraordinario",
        extensao="html",
    ),
    "tjpr": Portal(
        add_search_page,
        COLUNAS_TJPR,
        (80, 5),
        unica="quilombola",
        inicio=_inicio_tjpr,
        pausas=4,
        extensao="html",
    ),
    "tjrj": Portal(
        _pagina_tjrj,
        {
            "processo",
            "classe",
            "orgao_julgador",
            "relator",
            "ementa",
            "data_julgamento",
            "data_publicacao",
            "cod_documento",
            "competencia",
        },
        (20, 2),
        unica="usucapiao extraordinario predio rural familia",
        inicio=_inicio_tjrj,
        argumentos={"competencia": 1, "turmas_recursais": False, "ano_inicio": 2024, "ano_fim": 2024},
    ),
    "tjrn": Portal(
        _pagina_tjrn,
        {"processo", "classe", "orgao_julgador", "colegiado", "relator", "tipo_decisao", "data_julgamento", "ementa"},
        (20, 10),
    ),
    "tjro": Portal(
        pagina_tjro,
        {
            "processo",
            "tipo",
            "classe",
            "orgao_julgador",
            "orgao_julgador_colegiado",
            "relator",
            "assunto",
            "data_julgamento",
            "data_publicacao",
            "ementa",
        },
        (20, 10),
    ),
    "tjrs": Portal(
        pagina_tjrs, {"processo", "ementa", "url", "relator", "orgao_julgador", "data_julgamento"}, (20, 10)
    ),
    "tjsc": Portal(
        pagina_tjsc,
        {"processo", "relator", "orgao_julgador", "data_julgamento", "data_publicacao", "ementa", "decisao"},
        (20, 9),
        unica="plano saude paciente doenca rara",
        extensao="html",
    ),
    "tjto": Portal(
        lambda pesquisa, numero, sample: post_tjto(pesquisa, start=20 * (numero - 1), sample_path=sample),
        {
            "processo",
            "uuid",
            "classe",
            "tipo_julgamento",
            "assunto",
            "competencia",
            "relator",
            "data_autuacao",
            "data_julgamento",
            "processo_link",
        },
        (40, 9),
        unica='"alimentos avoengos"',
        extensao="html",
    ),
}

# Cenário: pesquisa (``None``, a ``unica`` do portal), samples de cada página e ``paginas``.
CENARIOS: dict[str, tuple[str | None, tuple[str, ...], Any]] = {
    "paginado": ("dano moral", ("results_normal_page_01", "results_normal_page_02"), range(1, 3)),
    "unica": (None, ("single_page",), 1),
    "vazio": ("juscraper_probe_zero_hits_xyzqwe", ("no_results",), 1),
}


def rodar(sigla: str, cenario: str, **construtor: Any) -> pd.DataFrame:
    """Registra os mocks do ``cenario`` no portal e devolve o ``cjsg`` dele."""
    portal = PORTAIS[sigla]
    pesquisa, samples, paginas = CENARIOS[cenario]
    pesquisa = pesquisa or portal.unica
    portal.inicio(pesquisa)
    for numero, nome in enumerate(samples, start=1):
        portal.pagina(pesquisa, numero, f"cjsg/{nome}.{portal.extensao}")
    df: pd.DataFrame = jus.scraper(sigla, **construtor).cjsg(pesquisa, paginas=paginas, **portal.argumentos)
    return df
