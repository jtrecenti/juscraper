"""Leitura da busca de atos do CNJ (``atos.cnj.jus.br``) e da página de cada ato."""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import urljoin

from juscraper.common.sob_demanda import pd

from ...common.texto import html_para_texto
from ...core.exceptions import PaginaInesperadaError
from ...core.html import HtmlElement, css_first, css_select, element_text, inner_html, parse_html, remover_elemento
from ...core.tabelas import coerce_br_date_columns, tabela

ATOS_URL = "https://atos.cnj.jus.br/atos"

_DO_PORTAL = ["tipo", "numero", "data", "origem", "situacao", "ementa"]
_COLUNAS_DA_LISTA = ["id_ato", *_DO_PORTAL, "url"]

_ID_DO_ATO = re.compile(r"detalhar/(\d+)")

#: O começo do rótulo na página do ato -> a coluna.
_ROTULOS = {
    "Identificação": "identificacao",
    "Apelido": "apelido",
    "Temas": "temas",
    "Ementa": "ementa",
    "Situação STF": "situacao_stf",
    "Situação": "situacao",
    "Origem": "origem",
    "Fonte": "fonte",
    "Alteração": "alteracao",
    "Legislação Correlata": "legislacao_correlata",
    "Observação": "observacao",
}
_COLUNAS_DO_ATO = [
    "id_ato", *_ROTULOS.values(), "texto", "texto_com_riscado", "url_original", "url_compilado", "motivo_falha",
]
#: Os dois links que abrem o texto. O endereço do PDF que não existe para na pasta.
_PDFS = {"Texto Original": "url_original", "Texto Compilado": "url_compilado"}
_PASTA_DOS_PDFS = "/files/"
_RISCADO = "s, strike, del"


def url_do_ato(id_ato: str) -> str:
    """O endereço da página do ato."""
    return f"{ATOS_URL}/detalhar/{id_ato}"


def ler_linhas(doc: HtmlElement) -> list[dict[str, Any]] | None:
    """Os atos da página de resultados; ``None`` se ela não traz a tabela.

    Raises:
        PaginaInesperadaError: Uma linha sem as seis células ou sem o link do ato.
    """
    corpo = css_first(doc, "table.table tbody")
    if corpo is None:
        return None
    linhas = []
    for tr in css_select(corpo, "tr"):
        celulas = [" ".join(element_text(td).split()) or None for td in css_select(tr, "td")]
        link = css_first(tr, "a[href]")
        achado = None if link is None else _ID_DO_ATO.search(link.get("href") or "")
        if achado is None or len(celulas) != len(_DO_PORTAL):
            raise PaginaInesperadaError(
                f"CNJ atos: linha da lista fora do formato conhecido: {celulas}.",
                tribunal="CNJ", etapa="listar_atos", url=ATOS_URL,
            )
        id_ato = achado.group(1)
        linhas.append({"id_ato": id_ato, **dict(zip(_DO_PORTAL, celulas, strict=True)), "url": url_do_ato(id_ato)})
    return linhas


def tabela_de_atos(paginas: Iterable[str]) -> pd.DataFrame:
    """Uma linha por ato das páginas de resultados."""
    linhas = [linha for pagina in paginas for linha in ler_linhas(parse_html(pagina)) or []]
    return coerce_br_date_columns(tabela(linhas, _COLUNAS_DA_LISTA), ["data"])


def _texto(valor: HtmlElement) -> str | None:
    """O texto do campo, um parágrafo por linha; o ``---`` do portal é campo vazio."""
    texto = html_para_texto(inner_html(valor))
    return None if texto in {"", "---"} else texto


def _texto_do_ato(valor: HtmlElement, url: str) -> dict[str, str | None]:
    """Os endereços dos PDFs e o texto do ato, com e sem o que a página risca. Consome ``valor``."""
    campos: dict[str, str | None] = dict.fromkeys(_PDFS.values())
    for link in css_select(valor, "a[href]"):
        if (coluna := _PDFS.get(" ".join(element_text(link).split()))) and campos[coluna] is None:
            endereco = urljoin(url, link.get("href"))
            if _PASTA_DOS_PDFS not in endereco:  # o link do próprio texto, para outra norma
                continue
            campos[coluna] = None if endereco.endswith(_PASTA_DOS_PDFS) else endereco
            remover_elemento(link)
    campos["texto_com_riscado"] = _texto(valor)
    pelo_estilo = [item for item in css_select(valor, "[style]") if "line-through" in item.get("style", "").lower()]
    for riscado in [*css_select(valor, _RISCADO), *pelo_estilo]:
        remover_elemento(riscado)
    campos["texto"] = _texto(valor)
    return campos


def tabela_dos_detalhes(linhas: list[dict[str, Any]]) -> pd.DataFrame:
    """Uma linha por ato lido por :func:`ler_ato`, ou que falhou, sempre com as mesmas colunas."""
    return pd.DataFrame(linhas, columns=_COLUNAS_DO_ATO)


def ler_ato(pagina: str | bytes, id_ato: str) -> dict[str, Any]:
    """Os campos da página do ato.

    Raises:
        PaginaInesperadaError: A página não traz a identificação ou o texto, ou o texto passa do campo dele.
    """
    url = url_do_ato(id_ato)
    ato: dict[str, Any] = {"id_ato": id_ato}
    for rotulo in css_select(parse_html(pagina), "div.identificacao"):
        nome, valor = element_text(rotulo, strip=True), rotulo.getnext()
        if valor is None:
            continue
        if nome == "Texto":
            if any(solto.strip() for solto in valor.xpath("following::text()")):
                raise PaginaInesperadaError(
                    f"CNJ atos: a página do ato {id_ato} traz texto fora do campo do texto, que sairia cortado.",
                    tribunal="CNJ", etapa="detalhar_atos", url=url,
                )
            ato |= _texto_do_ato(valor, url)
        elif coluna := next((coluna for comeco, coluna in _ROTULOS.items() if nome.startswith(comeco)), None):
            ato[coluna] = _texto(valor)
    if ato.get("temas"):
        ato["temas"] = ato["temas"].rstrip(";")
    if ato.get("identificacao") is None or "texto" not in ato:
        raise PaginaInesperadaError(
            f"CNJ atos: a página do ato {id_ato} não traz a identificação e o texto.",
            tribunal="CNJ", etapa="detalhar_atos", url=url,
        )
    return ato
