"""Captura os samples da base do Justiça em Números.

Da raiz do repositório::

    python -m tests.fixtures.capture.cnj

São dois pedidos, pelo caminho do raspador, e os dois samples são recortes:

- ``pagina.html``: os links da página que levam a um ZIP ou têm o texto do link da base, na ordem dela.
- ``base.zip``: algumas linhas e colunas da base e as mesmas variáveis do dicionário, com os nomes dos
  arquivos, os textos e a codificação do CNJ. O CSV da Justiça Federal por seção fica só com o cabeçalho.
"""
import csv
import io
import logging
import zipfile

import juscraper as jus
from juscraper.aggregators.cnj.justica_em_numeros import PAGINA_URL, ler_link
from juscraper.core.html import css_select, element_text, html_para_str, parse_html
from juscraper.core.http import requisitar_pelo_raspador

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


def main() -> None:
    """Captura a página e o ZIP que ela liga."""
    cnj = jus.scraper("cnj")

    def pedir(url: str) -> bytes:
        with cnj.intervalo_entre_pedidos.pedido(cnj.sleep_time):
            resposta = requisitar_pelo_raspador(cnj)("GET", url)
        return resposta.content

    pasta = samples_dir_for("cnj", "listar_justica_em_numeros")
    pagina = pedir(PAGINA_URL)
    dump(pasta / "pagina.html", recortar_pagina(pagina))
    dump(pasta / "base.zip", recortar_zip(pedir(ler_link(pagina))))
    logger.info("[cnj] wrote listar_justica_em_numeros")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
