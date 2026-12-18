"""Captura dos samples dos popups de pessoa do eSAJ (relatores, juízes prolatores, magistrados).

Cada tribunal grava ``pessoas/<lista>_min.html``, uma por chave de
``POPUPS_DE_PESSOAS`` do raspador (``relatores_2`` e ``juizes_prolatores_2``
nos seis; ``relatores_1``, o do ``cjpg``, no TJSP e no TJMS). A resposta é a
do ``spjGenericSearch.do`` com o nome vazio, a lista inteira, pedida como o
raspador a pede (:mod:`juscraper.courts._esaj.pessoas`).

A lista inteira tem milhares de linhas (TJSP: 7.044 relatores), e o sample é
um recorte: as primeiras linhas da grade, mais a primeira com os dois códigos
diferentes e a primeira com um código vazio, que exercitam a junção dos
códigos no ``id``. A contagem da grade (``textQtLinhasRow``) passa a ser a
das linhas mantidas, como a leitura confere.

Os nomes são de juízes e desembargadores, que ficam como estão
(``docs/_dev/testes.md`` > **Dados pessoais nos samples**).

Run from repo root::

    python -m tests.fixtures.capture._esaj_pessoas tjsp tjac tjal tjam tjce tjms
"""
from __future__ import annotations

import logging
import re
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup, Tag

import juscraper as jus
from juscraper.courts._esaj.download import _CHROME_HEADERS, _ESAJ_HEADERS
from juscraper.courts._esaj.pessoas import PopupDePessoas, corpo_da_busca, url_do_registro

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

PAUSA = 1.5
LINHAS_NO_INICIO = 3


def _codigos(linha: Tag, popup: PopupDePessoas) -> list[str]:
    celulas = {td.get("property"): td for td in linha.find_all("td", attrs={"property": True})}
    return [str(celulas[c].get("beanvalue") or "") if c in celulas else "" for c in popup.codigos]


def recortar_grade(html: str, popup: PopupDePessoas) -> str:
    """Mantém as primeiras linhas da grade e as que exercitam a junção dos códigos; acerta a contagem."""
    soup = BeautifulSoup(html, "html.parser")
    linhas = soup.find_all("tr", id=lambda valor: bool(valor) and valor.startswith("linha_"))
    mantidas = set(range(min(LINHAS_NO_INICIO, len(linhas))))
    if len(popup.codigos) > 1:
        codigos = [_codigos(tr, popup) for tr in linhas]
        diferentes = [i for i, c in enumerate(codigos) if all(c) and len(set(c)) > 1]
        um_vazio = [i for i, c in enumerate(codigos) if any(c) and not all(c)]
        mantidas.update(lista[0] for lista in (diferentes, um_vazio) if lista)
    for i, tr in enumerate(linhas):
        if i not in mantidas:
            tr.decompose()
    contagem = soup.find(id="textQtLinhasRow")
    if contagem is None:
        raise ValueError("a resposta não tem a grade do popup (textQtLinhasRow)")
    contagem.string = str(len(mantidas))
    # As linhas tiradas deixam o espaço entre elas; cada sequência de linhas em branco vira uma só.
    return re.sub(r"\n(?:[ \t\r]*\n)+", "\n", str(soup))


def capture_pessoas(sigla: str) -> None:
    """Grava ``pessoas/<lista>_min.html`` de cada popup de pessoa do tribunal.

    Lista que falha (erro HTTP, resposta sem a grade) mantém o sample anterior;
    as outras seguem.
    """
    scraper = jus.scraper(sigla)
    headers = _CHROME_HEADERS if scraper.CJSG_CHROME_UA else _ESAJ_HEADERS
    dest = samples_dir_for(sigla, "pessoas")
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    for chave, popup in scraper.POPUPS_DE_PESSOAS.items():
        time.sleep(PAUSA)
        try:
            scraper.session.get(f"{scraper.BASE_URL}{url_do_registro(popup)}", headers=headers, timeout=60)
            resposta = scraper.session.post(
                f"{scraper.BASE_URL}{popup.contexto}/spjGenericSearch.do",
                data=corpo_da_busca(popup), headers=headers, timeout=120,
            )
            resposta.raise_for_status()
            recorte = recortar_grade(resposta.content.decode("utf-8"), popup)
        except (requests.RequestException, ValueError) as exc:
            logger.warning("[%s] pessoas %s FAILED: %s; sample mantido", sigla, chave, exc)
            continue
        cabecalho = (
            f"<!-- Recorte da resposta real de {popup.contexto}/spjGenericSearch.do ({popup.tag}) do "
            f"{sigla.upper()},\n     capturada em {hoje} e recortada por recortar_grade, em "
            "tests/fixtures/capture/_esaj_pessoas.py:\n"
            f"     as {LINHAS_NO_INICIO} primeiras linhas da grade e as que exercitam a junção dos códigos. -->\n"
        )
        dump(dest / f"{chave}_min.html", (cabecalho + recorte).encode("utf-8"))
        logger.info("[%s] pessoas %s: %s → %s bytes", sigla, chave, len(resposta.content), len(recorte))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for tribunal in sys.argv[1:]:
        capture_pessoas(tribunal)
