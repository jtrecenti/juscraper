"""O ``cjsg`` de cada portal lê as respostas reais gravadas: busca de duas páginas, de uma e sem resultado.

Cada portal entra em :data:`PORTAIS` com o registro dos mocks (o pedido de
abertura, quando há, e o de cada página, com o corpo ou a query exatos), as
colunas mínimas e as linhas de cada sample. Os samples têm os mesmos nomes em
todos os portais: ``results_normal_page_01`` e ``_02`` da busca "dano moral",
``single_page`` de uma busca de página única e ``no_results`` da busca sem
resultado. O que é só de um portal (cabeçalhos, URL por página, ementa
completa) fica no ``test_cjsg_contract.py`` dele; TJMT, TJPE, TJRR, TRF3 e STM,
de samples com outros nomes ou buscas, ficam fora da tabela, com contratos
próprios.
"""
from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjrn.download import BASE_URL as TJRN_URL
from juscraper.courts.tjrn.download import build_cjsg_payload as payload_tjrn
from juscraper.courts.tjrn.schemas import InputCJSGTJRN
from tests._esaj import cjsg as esaj
from tests._helpers import load_sample
from tests.tjba.test_cjsg_contract import _add_page as pagina_tjba
from tests.tjdft.test_cjsg_contract import _add_page as pagina_tjdft
from tests.tjes.test_cjsg_contract import _add_page as pagina_tjes
from tests.tjmg._helpers import add_captcha, add_dwr, add_form
from tests.tjmg.test_cjsg_contract import _add_search as busca_tjmg
from tests.tjpa.test_cjsg_contract import _add_page as pagina_tjpa
from tests.tjpb._helpers import add_get_classes
from tests.tjpb.test_cjsg_contract import _add_post as pagina_tjpb
from tests.tjpi.test_cjsg_contract import _add_page as pagina_tjpi
from tests.tjpr._helpers import add_ementa_completa, add_home, add_search_page
from tests.tjrj.test_cjsg_contract import _add_form_get, _add_form_post, _add_xhr
from tests.tjro.test_cjsg_contract import _add_page as pagina_tjro
from tests.tjrs.test_cjsg_contract import _add_page as pagina_tjrs
from tests.tjsc.test_cjsg_contract import _add_page as pagina_tjsc
from tests.tjsp.test_cjsg_contract import _add_get as get_tjsp
from tests.tjsp.test_cjsg_contract import _add_post as post_tjsp
from tests.tjto.test_cjsg_contract import _add_post as post_tjto

Registro = Callable[..., Any]


def _nada(_pesquisa: str) -> None:
    """Portal sem pedido antes da primeira página."""


@dataclass(frozen=True)
class Portal:
    """O que os cenários precisam de um portal.

    ``pagina(pesquisa, numero, sample)`` registra a página ``numero`` da busca,
    com ``sample`` (``cjsg/<nome>.<extensao>``) no corpo; ``inicio(pesquisa)``,
    o que vem antes dela (sessão, formulário). ``linhas`` são as do cenário de
    duas páginas e as do de página única, buscado com ``unica``.
    """

    pagina: Registro
    colunas: set[str]
    linhas: tuple[int, int]
    unica: str = "mandado de seguranca"
    inicio: Registro = _nada
    extensao: str = "json"
    argumentos: dict[str, Any] = field(default_factory=dict)


def _esaj(sigla: str, linhas: tuple[int, int]) -> Portal:
    return Portal(
        lambda _pesquisa, numero, sample: esaj.add_get(sigla, numero, sample),
        esaj.COLUNAS,
        linhas,
        unica="usucapiao extraordinario predio rural familia",
        inicio=partial(esaj.add_post, sigla),
        extensao="html",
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
    add_form()
    add_captcha()
    add_dwr()


def _inicio_tjpr(_pesquisa: str) -> None:
    add_home()
    add_ementa_completa()


def _inicio_tjrj(pesquisa: str) -> None:
    _add_form_get()
    _add_form_post(pesquisa, ano_inicio="2024", ano_fim="2024")


def _pagina_tjrj(_pesquisa: str, numero: int, sample: str) -> None:
    """O TJRJ gravou os samples com o prefixo ``xhr_`` (``xhr_page_01.json``)."""
    _add_xhr(numero - 1, "xhr_" + sample.removeprefix("cjsg/").removeprefix("results_normal_"))


PORTAIS: dict[str, Portal] = {
    "tjac": _esaj("tjac", (40, 3)),
    "tjal": _esaj("tjal", (40, 7)),
    "tjam": _esaj("tjam", (20, 1)),
    "tjce": _esaj("tjce", (40, 16)),
    "tjms": _esaj("tjms", (200, 2)),
    "tjsp": Portal(
        lambda _pesquisa, numero, sample: get_tjsp(numero, sample),
        esaj.COLUNAS,
        (40, 20),
        unica="usucapiao extraordinario predio rural familia",
        inicio=post_tjsp,
        extensao="html",
    ),
    "tjba": Portal(
        lambda pesquisa, numero, sample: pagina_tjba(pesquisa, numero - 1, sample),
        {"processo", "relator", "orgao_julgador", "classe", "data_publicacao", "ementa"},
        (20, 10),
        unica="consumidor",
    ),
    "tjdft": Portal(
        pagina_tjdft,
        {"processo", "ementa", "relator", "orgao_julgador", "data_julgamento", "data_publicacao"},
        (20, 10),
    ),
    "tjes": Portal(
        pagina_tjes, {"processo", "ementa", "relator", "orgao_julgador", "classe", "assunto", "dt_juntada"}, (40, 20)
    ),
    "tjmg": Portal(
        lambda _pesquisa, numero, sample: busca_tjmg(sample, {"numeroRegistro": str(10 * numero - 9)}),
        {"processo", "relator", "data_julgamento", "data_publicacao", "ementa"},
        (20, 10),
        unica="homicidio qualificado dolo eventual",
        inicio=_inicio_tjmg,
        extensao="html",
    ),
    "tjpa": Portal(
        pagina_tjpa,
        {
            "processo", "tipo", "classe", "assunto", "relator",
            "orgao_julgador_colegiado", "data_julgamento", "data_publicacao", "ementa",
        },
        (50, 25),
    ),
    "tjpb": Portal(
        lambda pesquisa, numero, sample: pagina_tjpb(pesquisa, page=numero, sample_path=sample),
        {"processo", "ementa", "data_julgamento"},
        (20, 5),
        unica="usucapiao extraordinario imovel rural",
        inicio=lambda _pesquisa: add_get_classes(),
    ),
    "tjpi": Portal(
        pagina_tjpi,
        {"processo", "tipo", "classe", "assunto", "data_publicacao", "ementa"},
        (50, 5),
        unica="mandado de seguranca usucapiao extraordinario",
        extensao="html",
    ),
    "tjpr": Portal(
        add_search_page,
        {"processo", "orgao_julgador", "relator", "data_julgamento", "ementa"},
        (80, 5),
        unica="quilombola",
        inicio=_inicio_tjpr,
        extensao="html",
    ),
    "tjrj": Portal(
        _pagina_tjrj,
        {
            "processo", "classe", "orgao_julgador", "relator",
            "ementa", "data_julgamento", "data_publicacao", "cod_documento",
        },
        (20, 2),
        unica="usucapiao extraordinario predio rural familia",
        inicio=_inicio_tjrj,
        argumentos={"ano_inicio": 2024, "ano_fim": 2024},
    ),
    "tjrn": Portal(
        _pagina_tjrn,
        {"processo", "classe", "orgao_julgador", "colegiado", "relator", "tipo_decisao", "data_julgamento", "ementa"},
        (20, 10),
    ),
    "tjro": Portal(
        pagina_tjro,
        {
            "processo", "tipo", "classe", "orgao_julgador", "orgao_julgador_colegiado",
            "relator", "assunto", "data_julgamento", "data_publicacao", "ementa",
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
            "processo", "uuid", "classe", "tipo_julgamento", "assunto",
            "competencia", "relator", "data_autuacao", "data_julgamento", "processo_link",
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


@pytest.mark.parametrize("cenario", list(CENARIOS))
@pytest.mark.parametrize("sigla", list(PORTAIS))
@pytest.mark.usefixtures("txtcaptcha_falso")  # o TJMG resolve um captcha antes da busca
@responses.activate
def test_cjsg_le_os_samples(sigla, cenario, mocker, monkeypatch, tmp_path):
    """Colunas mínimas, todas as linhas dos samples e, na busca paginada, o processo de cada linha."""
    mocker.patch("time.sleep")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))  # a pasta em que o eSAJ grava as páginas
    portal = PORTAIS[sigla]

    df = rodar(sigla, cenario)

    assert set(df.columns) >= portal.colunas
    assert len(df) == {"paginado": portal.linhas[0], "unica": portal.linhas[1], "vazio": 0}[cenario]
    if cenario == "paginado":  # página de resultados comuns: cada linha com o seu processo
        assert (df["processo"].fillna("").astype(str) != "").all()
        assert df["processo"].nunique() > 1


@pytest.mark.parametrize(
    ("sigla", "pesquisa", "linhas"),
    [
        ("tjac", "usucapiao rural familia", 5),
        # O formulário do TJAL só mostra a caixa de acórdãos, mas o eSAJ
        # responde à busca com ``tipoDecisaoSelecionados=D`` com a aba de monocráticas.
        ("tjal", "usucapiao predio rural", 2),
        ("tjam", "usucapiao predio rural", 1),
        ("tjce", "usucapiao predio rural", 9),
        ("tjms", "usucapiao", 6),
    ],
)
@responses.activate
def test_esaj_monocraticas_de_uma_pagina(sigla, pesquisa, linhas, mocker, tmp_path):
    """Busca de monocráticas: ``D`` no POST e no GET, e um GET só, porque o total cabe em uma página.

    A contagem pelo input ``-D`` está em ``TestCJSGNResultsInputDeclarado``.
    """
    mocker.patch("time.sleep")
    esaj.add_post(sigla, pesquisa, tipo_decisao="monocratica")
    esaj.add_get(sigla, 1, "cjsg/monocratica_single_page.html", tipo_decisao="monocratica")

    df = jus.scraper(sigla, download_path=str(tmp_path)).cjsg(pesquisa, tipo_decisao="monocratica")

    assert set(df.columns) >= esaj.COLUNAS
    assert len(df) == linhas
    assert len(responses.calls) == 2
