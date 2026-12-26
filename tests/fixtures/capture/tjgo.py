"""Capture cjsg samples for TJGO.

Run from repo root, on a machine with a screen and the ``navegador`` extra::

    python -m tests.fixtures.capture.tjgo                 # tudo
    python -m tests.fixtures.capture.tjgo inteiro_teor    # só o inteiro teor
    python -m tests.fixtures.capture.tjgo com_ponto       # só cjsg/processo_com_ponto.html
    python -m tests.fixtures.capture.tjgo sem_lista       # só cjsg/total_sem_lista.html
    python -m tests.fixtures.capture.tjgo faltando        # só cjsg/faltando_na_lista.html

Saves raw HTML responses (Projudi) under ``tests/tjgo/samples/cjsg/``. The
search checks a Cloudflare Turnstile token, minted in the local Chrome by the
scraper's own generator: the first page of each search goes with a fresh
token, the next page of the same search without one, in the same session.
``recusada.html`` is "dano moral" without the token, in a new session: the
refusal. Each page is checked as the scraper checks it, and nothing is written
before all of them pass. The token is not echoed in the response; the script
checks that, and the names of private persons go through the usual
pseudonymization of ``dump``. ``consulta_jurisprudencia.js`` is the form's
script, whose ``tipos`` list is the source of the ``id_serventia_subtipo`` values.
``processo_com_ponto.html`` has the old decisions whose number comes with a dot
instead of the hyphen (``5447441.46.2017.8.09.0051``).
``total_sem_lista.html`` is a search in the period whose decisions the portal
counts but does not list (25/12/2026): the total and the pagination, no result.
``faltando_na_lista.html`` is a whole search, in one page, that counts 4
decisions and lists 3 (26/12/2026).

``tests/tjgo/samples/inteiro_teor/`` has the answers of the "Baixar Inteiro
teor" button: the PDF (replaced by a fictitious one in ``dump``, since it names
the parties), the refusal without a token, in a new session, and the page for an
unknown id, with a token. All three come with HTTP 200 (24/12/2026). The last
page echoes the IP of the request, which is zeroed.
"""
import logging
import re
import sys
from collections.abc import Mapping
from urllib.parse import urljoin

import requests

import juscraper as jus
from juscraper.core.download import tem_cabecalho_pdf
from juscraper.core.token_no_navegador import ChromeDoCaptcha
from juscraper.courts.tjgo.acordao import _MARCA_SEM_DOCUMENTO, parametros_do_arquivo
from juscraper.courts.tjgo.download import (
    _RESPOSTA_DA_BUSCA,
    CODIFICACAO,
    SEARCH_URL,
    _extract_total,
    build_cjsg_payload,
)
from juscraper.courts.tjgo.parse import n_resultados
from juscraper.courts.tjgo.schemas import InputCJSGTJGO
from juscraper.courts.tjgo.turnstile import TURNSTILE_DO_TJGO, recusou
from juscraper.utils.pagination import exigir_pagina

from ._util import dump, dump_juntos, samples_dir_for

logger = logging.getLogger("tests.fixtures.capture.tjgo")

SEM_TOKEN = ""
TAMANHO_MAXIMO = 50
# Um resultado em 23/12/2026; o termo tem acento e aspas, que vão em ISO-8859-1.
PESQUISA_DE_UM_RESULTADO = '"usucapião extraordinária" "imóvel rural" familiar herdeiros'

# (arquivo, pesquisa, página, se leva token, o que a página tem de ser). A página 2 vai na sessão da 1, sem token.
BUSCAS = (
    ("results_normal_page_01.html", "dano moral", 1, True, "com resultados"),
    ("results_normal_page_02.html", "dano moral", 2, False, "com resultados"),
    # O Projudi entrega páginas com menos itens que o tamanho pedido (8 de 10 em 23/12/2026).
    ("pagina_incompleta.html", "divórcio", 1, True, "incompleta"),
    ("single_page.html", PESQUISA_DE_UM_RESULTADO, 1, True, "um resultado"),
    ("no_results.html", "juscraper_probe_zero_hits_xyzqwe", 1, True, "vazia"),
)
# Pedido -> (arquivo, filtros, o que a página tem de ser). Cada busca, por "recurso" se os filtros não trazem outra
# ``pesquisa``, vai numa sessão nova.
BUSCAS_COM_FILTROS = {
    "com_ponto": (
        "processo_com_ponto.html",
        {"id_area": "2", "data_publicacao_inicio": "01/05/2020", "data_publicacao_fim": "31/05/2020"},
        "com ponto no número",
    ),
    "sem_lista": (
        "total_sem_lista.html",
        {"id_area": "1", "data_publicacao_inicio": "01/05/2021", "data_publicacao_fim": "31/05/2021"},
        "com total e sem lista",
    ),
    "faltando": (
        "faltando_na_lista.html",
        {"pesquisa": "divórcio", "data_publicacao_inicio": "01/08/2024", "data_publicacao_fim": "31/08/2024"},
        "página única faltando decisão",
    ),
}
_TITULO_COM_PONTO = re.compile(r"<h4>\s*\d{7}\.\d{2}\.\d{4}\.8\.09\.\d{4}")


def _conferir(filename: str, html: str, esperado: str) -> None:
    """Levanta ``SystemExit`` se a página não é a esperada; ``PaginaInesperadaError`` se não é a da busca."""
    n_itens = n_resultados(exigir_pagina(html, _RESPOSTA_DA_BUSCA, url=SEARCH_URL)) or 0
    total = _extract_total(html)
    ok = {
        "com resultados": n_itens == 10,
        "incompleta": 0 < n_itens < 10 and (total or 0) > 10,
        "um resultado": n_itens == 1 and total == 1,
        "vazia": n_itens == 0 and not recusou(html),
        "com ponto no número": n_itens > 0 and len(_TITULO_COM_PONTO.findall(html)) == n_itens,
        "com total e sem lista": n_itens == 0 and bool(total),
        "página única faltando decisão": 0 < n_itens < (total or 0) <= TAMANHO_MAXIMO,
        "recusada": n_itens == 0 and recusou(html),
    }[esperado]
    if not ok:
        raise SystemExit(
            f"[tjgo] {filename}: esperada a página {esperado}, veio com {n_itens} resultado(s), total {total}, "
            f"recusa={recusou(html)}. Nada foi gravado."
        )


def _post(
    session: requests.Session, pesquisa: str, pagina: int, token: str, filtros: Mapping[str, str] | None = None
) -> bytes:
    corpo = build_cjsg_payload(InputCJSGTJGO.model_validate({"pesquisa": pesquisa, **(filtros or {})}), pagina, token)
    resp = session.post(SEARCH_URL, data=corpo, timeout=90)
    resp.raise_for_status()
    return _sem_o_token(resp.content, token, pesquisa)


def _sem_o_token(conteudo: bytes, token: str, pedido: str) -> bytes:
    """``conteudo``, se não repete o ``token``, que não pode ir para o sample."""
    if token and token.encode() in conteudo:
        raise SystemExit(f"[tjgo] a resposta a {pedido!r} repete o token do Turnstile. Nada foi gravado.")
    return conteudo


def capturar_com_filtros(chrome: ChromeDoCaptcha, pedido: str) -> dict[str, bytes]:
    """Faz, numa sessão nova, a busca de ``BUSCAS_COM_FILTROS`` e devolve a página conferida."""
    nome, filtros, esperado = BUSCAS_COM_FILTROS[pedido]
    conteudo = _post(jus.scraper("tjgo").session, "recurso", 1, chrome.token(), filtros)
    _conferir(nome, conteudo.decode(CODIFICACAO), esperado)
    return {nome: conteudo}


def capturar(chrome: ChromeDoCaptcha) -> dict[str, bytes]:
    """Faz as buscas e devolve o conteúdo de cada arquivo, conferido."""
    arquivos: dict[str, bytes] = {}
    session = jus.scraper("tjgo").session
    for filename, pesquisa, pagina, com_token, esperado in BUSCAS:
        conteudo = _post(session, pesquisa, pagina, chrome.token() if com_token else SEM_TOKEN)
        _conferir(filename, conteudo.decode(CODIFICACAO), esperado)
        arquivos[filename] = conteudo
    recusada = _post(jus.scraper("tjgo").session, "dano moral", 1, SEM_TOKEN)
    _conferir("recusada.html", recusada.decode(CODIFICACAO), "recusada")
    arquivos["recusada.html"] = recusada
    arquivos["consulta_jurisprudencia.js"] = _script_do_formulario(session, recusada.decode(CODIFICACAO))
    return arquivos


def _script_do_formulario(session: requests.Session, html: str) -> bytes:
    """O script do formulário que a página da busca carrega (``js/ConsultaJurisprudencia.js?v=...``)."""
    src = re.search(r'src="([^"]*js/ConsultaJurisprudencia\.js[^"]*)"', html)
    if src is None:
        raise SystemExit("[tjgo] a página da busca não carrega js/ConsultaJurisprudencia.js. Nada foi gravado.")
    resp = session.get(urljoin(SEARCH_URL, src.group(1)), timeout=60)
    resp.raise_for_status()
    if b"const tipos" not in resp.content:
        raise SystemExit("[tjgo] consulta_jurisprudencia.js veio sem a lista tipos. Nada foi gravado.")
    return resp.content


# O primeiro resultado de ``cjsg/results_normal_page_01.html``.
ID_ARQUIVO = "591273812"
_IP = re.compile(rb"\b\d{1,3}(?:\.\d{1,3}){3}\b")


def _baixar_arquivo(id_arquivo: str, token: str) -> bytes:
    """O POST do botão, numa sessão nova: sem token, o portal recusa."""
    params = parametros_do_arquivo(id_arquivo, token)
    resp = jus.scraper("tjgo").session.post(SEARCH_URL, params=params, timeout=90)
    if resp.status_code != requests.codes.ok:
        raise SystemExit(f"[tjgo] id_arquivo {id_arquivo}: HTTP {resp.status_code}. Nada foi gravado.")
    return _sem_o_token(resp.content, token, id_arquivo)


def capturar_inteiro_teor(chrome: ChromeDoCaptcha) -> dict[str, bytes]:
    """Pede o arquivo e devolve o conteúdo de cada sample, conferido."""
    recusado = _baixar_arquivo(ID_ARQUIVO, SEM_TOKEN)
    acordao = _baixar_arquivo(ID_ARQUIVO, chrome.token())
    indisponivel = _baixar_arquivo("1", chrome.token())
    if not (
        recusou(recusado.decode(CODIFICACAO))
        and tem_cabecalho_pdf(acordao)
        and _MARCA_SEM_DOCUMENTO in indisponivel.decode(CODIFICACAO)
    ):
        raise SystemExit("[tjgo] uma resposta do inteiro teor mudou. Nada foi gravado.")
    return {
        "acordao.pdf": acordao,
        "recusado.html": recusado,
        "indisponivel.html": _IP.sub(b"0.0.0.0", indisponivel),
    }


def main() -> None:
    """Capture the cjsg and inteiro teor samples for TJGO."""
    logging.basicConfig(level=logging.INFO, format="[tjgo] %(message)s")
    pedidos = sys.argv[1:] or ["inteiro_teor", "cjsg", *BUSCAS_COM_FILTROS]
    with ChromeDoCaptcha(TURNSTILE_DO_TJGO) as chrome:
        inteiro_teor = capturar_inteiro_teor(chrome) if "inteiro_teor" in pedidos else {}
        arquivos = capturar(chrome) if "cjsg" in pedidos else {}
        for pedido in BUSCAS_COM_FILTROS:
            if pedido in pedidos:
                arquivos |= capturar_com_filtros(chrome, pedido)
    for nome, conteudo in inteiro_teor.items():
        dump(samples_dir_for("tjgo", "inteiro_teor") / nome, conteudo)
    dump_juntos(samples_dir_for("tjgo", "cjsg"), arquivos)


if __name__ == "__main__":
    main()
