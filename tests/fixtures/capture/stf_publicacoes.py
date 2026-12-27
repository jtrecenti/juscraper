"""Captura os samples do que o STF publica em arquivo: os informativos e as estatísticas.

Da raiz do repositório::

    python -m tests.fixtures.capture.stf_publicacoes

São quatro pedidos, pelo caminho do raspador. A planilha das classes fica
inteira. As outras três são recortes:

- ``listar_informativos/informativos.xlsx``: de cada linha escolhida em
  :func:`_escolhida`, as células como vieram; as outras 11 mil linhas saem.
- ``listar_estatisticas/movimento.mhtml`` e ``controle_concentrado.mhtml``: saem
  as imagens e, do ``style`` de cada elemento, tudo menos a posição. Os textos e
  os números ficam todos.
"""
import email
import io
import logging
import quopri
import re
import zipfile
from email import policy

from lxml import etree

from juscraper.courts.stf.client import STFScraper
from juscraper.courts.stf.estatisticas import SERIES
from juscraper.courts.stf.informativos import INFORMATIVOS_URL

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_ABA = "xl/worksheets/sheet1.xml"


def _escolhida(posicao: int, linha: etree._Element, vistos: set[str]) -> bool:
    """O cabeçalho, as duas primeiras, uma do nº 1 e a primeira linha de cada caso raro."""
    if posicao == 0:  # o cabeçalho tem todas as colunas, e contaria como todos os casos
        return True
    valores = {celula.get("r", "").rstrip("0123456789"): "".join(celula.itertext()) for celula in linha}
    casos = {
        "sem data": not valores.get("G"),
        "tema de repercussão geral": bool(valores.get("T")),
        "redator": bool(valores.get("I")),
        "tese": bool(valores.get("N")),
        "incidente": bool(valores.get("D")),
        "suspenso": valores.get("L") == "Suspenso",
        "virtual": valores.get("K") == "Virtual",
        "nº 1": valores.get("A") == "1",
    }
    novos = {caso for caso, tem in casos.items() if tem} - vistos
    vistos |= novos
    return posicao < 3 or bool(novos)


def recortar_planilha(conteudo: bytes) -> bytes:
    """A planilha só com as linhas de :func:`_escolhida`."""
    saida = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(conteudo)) as origem, zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as destino:
        for nome in origem.namelist():
            dados = origem.read(nome)
            if nome == _ABA:
                raiz = etree.fromstring(dados, etree.XMLParser(huge_tree=True))
                vistos: set[str] = set()
                dados_da_aba = next(raiz.iter(f"{_NS}sheetData"))
                for posicao, linha in enumerate(list(dados_da_aba)):
                    if not _escolhida(posicao, linha, vistos):
                        dados_da_aba.remove(linha)
                dados = etree.tostring(raiz, encoding="UTF-8", xml_declaration=True)
            destino.writestr(zipfile.ZipInfo(nome, (2026, 12, 27, 0, 0, 0)), dados, zipfile.ZIP_DEFLATED)
    return saida.getvalue()


def _so_a_posicao(estilo: re.Match[str]) -> str:
    medidas = re.findall(r"(?:^|;)((?:position|left|top):[^;]*)", estilo.group(1))
    return f'style="{";".join(medidas)}"' if medidas else ""


def recortar_pagina(conteudo: bytes) -> bytes:
    """A página salva sem as imagens e com o ``style`` reduzido à posição."""
    mensagem = email.message_from_bytes(conteudo, policy=policy.default)
    html = next(parte for parte in mensagem.walk() if parte.get_content_type() == "text/html")
    texto = re.sub(r'style="([^"]*)"', _so_a_posicao, quopri.decodestring(str(html.get_payload())).decode("utf-8"))
    cabecalho = conteudo[: conteudo.index(b"<html>") - len(b"=EF=BB=BF")]
    return cabecalho + quopri.encodestring(texto.encode("utf-8")) + b"\n--boundary1--\n"


def main() -> None:
    """Captura os quatro arquivos."""
    stf = STFScraper()
    baixar = stf._arquivo_publicado  # noqa: SLF001 - o arquivo cru, sem o parser  # pylint: disable=protected-access
    dump(samples_dir_for("stf", "listar_informativos") / "informativos.xlsx",
         recortar_planilha(baixar(INFORMATIVOS_URL)))
    pasta = samples_dir_for("stf", "listar_estatisticas")
    for serie, (url, _ler) in SERIES.items():
        conteudo = baixar(url)
        if url.endswith(".xlsx"):
            dump(pasta / f"{serie}.xlsx", conteudo)
        else:
            dump(pasta / f"{serie}.mhtml", recortar_pagina(conteudo))
        logger.info("[stf] wrote listar_estatisticas/%s", serie)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
