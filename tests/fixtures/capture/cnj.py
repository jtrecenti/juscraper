"""Captura os samples do CNJ: a base do Justiça em Números e a busca de atos normativos.

Da raiz do repositório::

    python -m tests.fixtures.capture.cnj

A base leva dois pedidos, pelo caminho do raspador, e os dois samples são recortes:

- ``pagina.html``: os links da página que levam a um ZIP ou têm o texto do link da base, na ordem dela.
- ``base.zip``: algumas linhas e colunas da base e as mesmas variáveis do dicionário, com os nomes dos
  arquivos, os textos e a codificação do CNJ. O CSV da Justiça Federal por seção fica só com o cabeçalho.

Os atos levam nove: o formulário, cinco respostas da busca e três atos. Saem inteiros, menos a lista de assuntos, que
o portal manda num comentário de 60 KB em toda página da busca.
"""
import csv
import io
import logging
import re
import sys
import zipfile
from functools import partial
from typing import Any

import requests

import juscraper as jus
from juscraper.aggregators.cnj.atos_download import params_da_busca
from juscraper.aggregators.cnj.atos_parse import ATOS_URL, url_do_ato
from juscraper.aggregators.cnj.client import CNJScraper
from juscraper.aggregators.cnj.justica_em_numeros import PAGINA_URL, ler_link
from juscraper.aggregators.cnj.schemas import InputListarAtosCNJ
from juscraper.core.html import css_select, element_text, html_para_str, parse_html
from juscraper.core.http import RequestFn, requisitar_pelo_raspador

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

COLUNAS = [
    "ano", "justica", "sigla", "seq_orgao", "dsc_tribunal", "uf_sede", "pib", "ch", "mag", "dpj", "kstm", "eo1",
]
ANOS = {"2019", "2025"}
SIGLAS = {"TJ", "TJAC", "TJSP", "TRT", "TRT2", "STM", "AudM", "JMU", "nd"}


def recortar_pagina(pagina: bytes) -> bytes:
    """Os links de ZIP e os de texto igual ao da base, um por linha."""
    links = [
        html_para_str(link, with_tail=False) for link in css_select(parse_html(pagina), "a[href]")
        if link.get("href", "").endswith(".zip") or element_text(link, strip=True) == "Base de dados para download"
    ]
    return ("<html><body>\n" + "\n".join(links) + "\n</body></html>\n").encode("utf-8")


def _recortar_csv(nome: str, conteudo: bytes) -> bytes:
    linhas = list(csv.reader(io.StringIO(conteudo.decode("cp1252")), delimiter=";"))
    if nome.startswith("JN_"):
        onde = {coluna: linhas[0].index(coluna) for coluna in COLUNAS}
        escolhidas = [li for li in linhas[1:] if li[onde["ano"]] in ANOS and li[onde["sigla"]] in SIGLAS]
        linhas = [[linha[posicao] for posicao in onde.values()] for linha in (linhas[0], *escolhidas)]
    elif nome.startswith("BD_"):
        linhas = linhas[:1]
    else:
        linhas = [linhas[0], *(linha for linha in linhas[1:] if linha[0] in COLUNAS)]
    saida = io.StringIO()
    csv.writer(saida, delimiter=";", lineterminator="\r\n").writerows(linhas)
    return saida.getvalue().encode("cp1252")


def recortar_zip(conteudo: bytes) -> bytes:
    """O ZIP com os mesmos arquivos, cada CSV recortado."""
    saida = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(conteudo)) as origem, zipfile.ZipFile(saida, "w") as destino:
        for item in origem.infolist():
            novo = zipfile.ZipInfo(item.filename, item.date_time)
            destino.writestr(novo, _recortar_csv(item.filename, origem.read(item)), zipfile.ZIP_DEFLATED)
    return saida.getvalue()


_COMENTARIO = re.compile(r"<!--.*?-->", re.DOTALL)

#: As buscas dos samples: arquivo -> (código do tipo, ano, página). As resoluções de 2009 cabem em poucas páginas.
BUSCAS = {
    "results_normal_page_01.html": ("7", 2009, 1),
    "results_normal_page_02.html": ("7", 2009, 2),
    "alem_do_total.html": ("7", 2009, 60),
    "single_page.html": ("26", None, 1),
    "no_results.html": ("7", 1990, 1),
}
#: Um ato alterado (com PDF compilado e trechos riscados), um revogado e um vigente.
ATOS = ("110", "161", "7250")


def capturar_base(pedir: RequestFn) -> None:
    """A página do Justiça em Números e o ZIP que ela liga."""
    pasta = samples_dir_for("cnj", "listar_justica_em_numeros")
    pagina = pedir("GET", PAGINA_URL).content
    dump(pasta / "pagina.html", recortar_pagina(pagina))
    dump(pasta / "base.zip", recortar_zip(pedir("GET", ler_link(pagina)).content))
    logger.info("[cnj] wrote listar_justica_em_numeros")


def capturar_atos(pedir: RequestFn) -> None:
    """O formulário, as páginas da busca e os atos."""
    pasta = samples_dir_for("cnj", "listar_atos")
    dump(pasta / "formulario.html", _COMENTARIO.sub("", pedir("GET", ATOS_URL).text).encode("utf-8"))
    for nome, (tipo, ano, pagina) in BUSCAS.items():
        params = params_da_busca(InputListarAtosCNJ(ano=ano), {"tipo": [tipo]}, pagina)
        dump(pasta / nome, _COMENTARIO.sub("", pedir("GET", ATOS_URL, params=params).text).encode("utf-8"))
    for id_ato in ATOS:
        dump(samples_dir_for("cnj", "detalhar_atos") / f"{id_ato}.html", pedir("GET", url_do_ato(id_ato)).content)
    logger.info("[cnj] wrote listar_atos, detalhar_atos")


def _pedir(cnj: CNJScraper, metodo: str, url: str, **kwargs: Any) -> requests.Response:
    with cnj.intervalo_entre_pedidos.pedido(cnj.sleep_time):
        return requisitar_pelo_raspador(cnj)(metodo, url, **kwargs)


def main() -> None:
    """Captura tudo; com argumentos (``base``, ``atos``), só a parte pedida."""
    pedir = partial(_pedir, jus.scraper("cnj"))
    partes = {"base": capturar_base, "atos": capturar_atos}
    for parte in sys.argv[1:] or partes:
        partes[parte](pedir)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
