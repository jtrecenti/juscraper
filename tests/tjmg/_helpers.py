"""Helpers compartilhados pelos contratos cjsg do TJMG.

As duas respostas pré-busca (captcha e DWR) são idênticas em todo cenário
(``add_sessao``); o formulário (``add_form``) só é pedido com filtro por nome.
O GET de ``pesquisaPalavrasEspelhoAcordao.do`` muda entre testes e vem de ``add_busca``.
``FALHAS_DE_REDE`` e ``add_captcha``/``add_dwr`` servem também ao ``cposg``, cujas
páginas do ``www4`` vêm de ``add_cposg``.
"""
from __future__ import annotations

from typing import Final

import pytest
import requests
import responses
from responses import matchers

from juscraper.courts.tjmg.client import TJMGScraper
from tests._helpers import (
    chamadas_para,
    load_sample,
    load_sample_bytes,
    params_enviados,
    query_param_subset_matcher,
    trocar,
)

BASE = "https://www5.tjmg.jus.br/jurisprudencia"
FORM_URL = f"{BASE}/formEspelhoAcordao.do"
IMAGEM_URL = f"{BASE}/captcha.svl"
SEARCH_URL = f"{BASE}/pesquisaPalavrasEspelhoAcordao.do"

TAMANHO_DOS_SAMPLES: Final = 10
"""Decisões por página nas respostas gravadas; o padrão do raspador é 50."""

CPOSG_BASE = "https://www4.tjmg.jus.br/juridico/sf"
RESULTADO_URL = f"{CPOSG_BASE}/proc_resultado2.jsp"
PARTES_URL = f"{CPOSG_BASE}/proc_partes_advogados2.jsp"

# Números dos samples de ``cposg/``: um recurso (``resultado_single``), dois (``resultado_multi``) e nenhum.
SINGLE = "00003597920208130205"
MULTI = "50003445720258130461"
NAO_ENCONTRADO = "12345678920208130024"
NUMEROS_401 = ["12345678920208130024", "12345678920208130025", "12345678920208130026", "12345678920208130027"]
"""Números cujo resultado responde 401 nos contratos do captcha (sessão sem captcha validado)."""

FALHAS_DE_REDE = [
    pytest.param(
        requests.exceptions.ChunkedEncodingError(
            ConnectionResetError(104, "Connection reset by peer")
        ),
        id="chunked-connection-reset",
    ),
    pytest.param(requests.ConnectionError("Connection reset by peer"), id="connection-error"),
    pytest.param(requests.ReadTimeout("read timeout=60"), id="read-timeout"),
]
"""Falhas de rede observadas no TJMG (#440), que os perfis HTTP retentam."""


def add_form() -> None:
    responses.add(
        responses.GET,
        FORM_URL,
        body=load_sample_bytes("tjmg", "cjsg/form_acordao.html"),
        status=200,
        content_type="text/html; charset=ISO-8859-1",
    )


def add_captcha(base: str = BASE, pasta: str = "cjsg") -> None:
    """Match qualquer ``captcha.svl?<timestamp>``; query é dinâmica.

    ``base`` e ``pasta`` trocam o portal: o ``cposg`` usa o ``www4`` e os samples de ``cposg/``.
    """
    responses.add(
        responses.GET,
        f"{base}/captcha.svl",
        body=load_sample_bytes("tjmg", f"{pasta}/captcha.png"),
        status=200,
        content_type="image/png",
    )


def add_dwr(base: str = BASE, pasta: str = "cjsg", body: bytes | None = None) -> None:
    """Resposta DWR da validação do captcha; ``body`` troca o sample (ex.: a recusa)."""
    responses.add(
        responses.POST,
        f"{base}/dwr/call/plaincall/ValidacaoCaptchaAction.isCaptchaValid.dwr",
        body=body if body is not None else load_sample_bytes("tjmg", f"{pasta}/dwr_validate.txt"),
        status=200,
        content_type="text/plain",
    )


def add_sessao() -> None:
    """Captcha e DWR, iguais em toda busca."""
    add_captcha()
    add_dwr()


def add_busca(sample: str, consulta: dict[str, str] | None = None) -> None:
    """GET da busca com ``cjsg/<sample>`` em bytes latin-1, só para a query string que contém ``consulta``.

    O raspador põe ``resp.encoding = "iso-8859-1"`` antes de ler ``resp.text``.
    """
    responses.add(
        responses.GET,
        SEARCH_URL,
        body=load_sample_bytes("tjmg", f"cjsg/{sample}"),
        status=200,
        content_type="text/html; charset=ISO-8859-1",
        match=[query_param_subset_matcher(consulta or {})],
    )


def add_falha_persistente(consulta: dict[str, str]) -> None:
    """Conexão derrubada em todas as tentativas do perfil do cjsg na página da busca que contém ``consulta``."""
    for _ in range(TJMGScraper.perfis_http["cjsg"].max_retries):
        responses.add(
            responses.GET,
            SEARCH_URL,
            body=requests.ConnectionError("reset"),
            match=[query_param_subset_matcher(consulta)],
        )


def add_cposg(
    url: str, numero: str, sample: str | None = None, status: int = 200, *, corpo: bytes | None = None
) -> None:
    """Página do ``cposg`` para o ``numero`` consultado em ``listaProcessos``.

    O corpo é o sample ``cposg/<sample>.html`` ou ``corpo``, já montado; sem os dois, vazio (ex.: o 401 ou o 500).
    """
    if corpo is None:
        corpo = b"" if sample is None else load_sample_bytes("tjmg", f"cposg/{sample}.html")
    responses.add(
        responses.GET,
        url,
        body=corpo,
        status=status,
        content_type="text/html; charset=ISO-8859-1",
        match=[matchers.query_param_matcher({"listaProcessos": numero})],
    )


def pagina_de_resultado(nome: str) -> str:
    """O sample ``cposg/resultado_<nome>.html``."""
    return load_sample("tjmg", f"cposg/resultado_{nome}.html", encoding="iso-8859-1")


def numeros_consultados() -> list[str]:
    """O ``listaProcessos`` de cada pedido à página de resultado, na ordem."""
    return [str(params_enviados(pedido)["listaProcessos"]) for pedido in chamadas_para("proc_resultado2.jsp")]


def add_captcha_cposg(*, recusado: bool = False) -> None:
    """Imagem e resposta DWR 3 reais do ``www4``; ``recusado`` troca o ``true`` da validação por ``false``."""
    add_captcha(CPOSG_BASE, "cposg")
    dwr = load_sample_bytes("tjmg", "cposg/dwr_validate.txt")
    add_dwr(CPOSG_BASE, "cposg", trocar(dwr, b'"0","0",true', b'"0","0",false') if recusado else dwr)


def add_cposg_numero(numero: str) -> None:
    """O resultado e as partes de ``SINGLE`` ou ``MULTI``; outro número, o resultado sem processo."""
    if numero == SINGLE:
        add_cposg(RESULTADO_URL, SINGLE, "resultado_single")
        add_cposg(PARTES_URL, "10000264083767001", "partes_single")
    elif numero == MULTI:
        add_cposg(RESULTADO_URL, MULTI, "resultado_multi")
        add_cposg(PARTES_URL, "10000261492847001", "partes_multi_1")
        add_cposg(PARTES_URL, "10000261492847002", "partes_multi_2")
    else:
        add_cposg(RESULTADO_URL, numero, "resultado_not_found")
