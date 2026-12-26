"""Mock da sequência de requisições do ``cjsg`` do TRF3 para os contratos.

A busca abre a aba da base (``GET home/index/{n}``), envia o formulário
(``POST Home/ResultadoTotais``, que responde 302 para a página 1) e lê as
demais páginas em ``GET Home/ListaResumida/2?np=N``. Os corpos vêm dos samples
capturados por ``tests/fixtures/capture/trf3_cjsg.py``; o 302 é o único
corpo sintético, porque o ``requests`` só precisa do ``Location``.
"""
from __future__ import annotations

import functools
import re
from typing import Final

import lxml.html
import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher

from juscraper.courts.trf3.cjsg_download import BASE_URL, BASES, INDEX_URL, PAGE_URL, SEARCH_URL
from juscraper.courts.trf3.cjsg_parse import SELETOR_DOCUMENTO
from tests._helpers import load_sample_bytes

FIRST_PAGE_URL = BASE_URL + "Home/ListaResumida/1"
REDIRECT_LOCATION = "/jurisprudencia/Home/ListaResumida/1?np=0"
HTML = "text/html; charset=utf-8"

#: Decisões por página nos samples; o padrão do raspador é maior, e a busca que os usa tem de pedir este.
TAMANHO_DOS_SAMPLES: Final = 10


def sample(nome: str) -> bytes:
    return load_sample_bytes("trf3", f"cjsg/{nome}")


#: Formulário servido no GET de abertura de cada base. O da aba de
#: monocráticas não foi capturado: ela não tem dropdown de órgão, e o corpo
#: só seria lido para o filtro de órgão, que o schema recusa nessa aba.
ABAS = {"turmas_recursais": "index_turmas_recursais.html"}


def add_search(
    payload: dict[str, str],
    first_page: str | bytes,
    *,
    base: str = "acordaos",
    aba: str | bytes | None = None,
    documentos: int | None = None,
) -> None:
    """Registra o GET de abertura, o POST (exato) e a página 1.

    ``aba`` troca o formulário servido no GET de abertura, para simular uma
    aba que perdeu o dropdown de órgão; sem ele vale o de :data:`ABAS`. Em
    ``bytes``, é o próprio corpo do formulário, montado no teste.
    ``first_page`` em ``bytes`` também é o próprio corpo.
    ``documentos`` completa a página 1 até esse número
    (:func:`pagina_com_documentos`), para o ``tamanho_pagina`` diferente do
    da captura.
    """
    indice = BASES[base][0]
    formulario = ABAS.get(base, "index_acordaos.html") if aba is None else aba
    corpo_1 = first_page if isinstance(first_page, bytes) else sample(first_page)
    corpo_aba = formulario if isinstance(formulario, bytes) else sample(formulario)
    responses.add(
        responses.GET,
        INDEX_URL.format(indice=indice),
        body=corpo_aba,
        status=200,
        content_type=HTML,
    )
    responses.add(
        responses.POST,
        SEARCH_URL,
        status=302,
        headers={"Location": REDIRECT_LOCATION},
        match=[urlencoded_params_matcher(payload, allow_blank=True)],
    )
    responses.add(
        responses.GET,
        FIRST_PAGE_URL,
        body=corpo_1 if documentos is None else pagina_com_documentos(corpo_1.decode(), documentos),
        status=200,
        content_type=HTML,
        match=[query_param_matcher({"np": "0"})],
    )


_CNJ_RE = re.compile(r"(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})")


def pagina_distinta(html: str, pagina: int) -> str:
    """O mesmo sample com outros processos, para servir como a ``pagina`` sem repetir outra.

    O ``cjsg`` levanta quando uma página traz os mesmos documentos de outra
    (o portal que ignora ``np``); os contratos que servem um sample só a
    várias páginas marcam o processo de cada documento com o número da página.
    """
    return _CNJ_RE.sub(rf"\1/p{pagina}", html)


def add_page(
    pagina: int,
    nome: str | None = None,
    *,
    distinta: bool = False,
    corpo: bytes | None = None,
    status: int = 200,
) -> None:
    """Registra a página ``pagina`` (``np``); ``distinta`` passa o sample por :func:`pagina_distinta`.

    ``corpo`` serve um corpo montado no teste no lugar do sample ``nome``, e
    ``status`` troca o 200 (o 403 do Akamai, por exemplo).
    """
    if corpo is None:
        assert nome is not None, "add_page precisa do sample ``nome`` ou do ``corpo``"
        corpo = sample(nome)
    responses.add(
        responses.GET,
        PAGE_URL,
        body=pagina_distinta(corpo.decode("utf-8"), pagina).encode("utf-8") if distinta else corpo,
        status=status,
        content_type=HTML,
        match=[query_param_matcher({"np": str(pagina)})],
    )


def corpo_busca(**campos: str) -> dict[str, str]:
    """POST body of the portal with every field empty or at its default."""
    body = {
        "txtPesquisaLivre": "",
        "chkAcordaos": "on",
        "chkMostrarLista": "on",
        "opcaoQtdePagina": str(TAMANHO_DOS_SAMPLES),
        "numero": "",
        "magistrado": "0",
        "data_inicial": "",
        "data_final": "",
        "data_tipo": "1",
        "classe": "0",
        "orgao": "0",
        "ementa": "",
        "indexacao": "",
        "hdnMagistrado": "",
        "hdnClasse": "",
        "hdnOrgao": "",
        "hdnOrgaoJef": "",
    }
    body.update(campos)
    return body


@functools.cache
def pagina_com_documentos(html: str, n: int) -> str:
    """O sample com ``n`` documentos: os dele, repetidos com outro processo até ``n``.

    Os samples foram capturados com 10 por página, e numa busca de várias
    páginas a página 1 tem de trazer o ``tamanho_pagina`` pedido
    (``exigir_pagina_cheia``): os contratos de 30 e 50 por página servem a
    página 1 completada.
    """
    doc = lxml.html.fromstring(html)
    documentos = doc.cssselect(SELETOR_DOCUMENTO)
    originais = [lxml.html.tostring(elemento, encoding="unicode") for elemento in documentos]
    ultimo = documentos[-1]
    pai = ultimo.getparent()
    assert pai is not None
    posicao = pai.index(ultimo) + 1
    for indice in range(len(originais), n):
        marcado = _CNJ_RE.sub(rf"\1/c{indice}", originais[indice % len(originais)])
        pai.insert(posicao, lxml.html.fromstring(marcado))
        posicao += 1
    return lxml.html.tostring(doc, encoding="unicode")
