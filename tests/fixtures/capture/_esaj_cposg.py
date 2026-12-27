"""Captura dos samples do ``cposg`` no TJAL, no TJCE e no TJMS.

O TJAC e o TJAM não passam por aqui: as páginas de 2º grau deles, com todas as movimentações, já estão em
``samples/acordao/``, gravadas por ``capture_acordao_samples``. Os arquivos têm os mesmos nomes
de lá, e ``tests/_helpers.py`` os registra igual:

- ``cposg/search.html``: a busca pelo CNJ, que lista os processos ou abre o único que há;
- ``cposg/show_<cdProcesso>.html``: a página de cada processo listado;
- ``cposg/movimentacoes_<cdProcesso>_<n>.html``: as páginas de ``carregarMovimentacoesAjax.do``, contadas de zero,
  no tribunal que não põe as movimentações na página do processo (TJAL e TJMS);
- ``cposg/search_sem_informacoes.html``: a busca de um número sem processo.

Os nomes das partes e dos advogados saem trocados; os dos magistrados ficam.
"""
from __future__ import annotations

import logging
import re
import tempfile
from collections import Counter
from collections.abc import Iterable
from html.entities import codepoint2name
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import requests

import juscraper as jus

from ._util import dump, gravacao_conjunta, respostas_da_sessao, samples_dir_for

logger = logging.getLogger(__name__)


def _nome_do_sample(resposta: requests.Response, paginas: Counter[str]) -> str:
    """O arquivo da ``resposta``; ``paginas`` conta as de movimentações já vistas de cada processo."""
    url = urlsplit(resposta.url)
    parametros = parse_qs(url.query)
    rota = url.path.rsplit("/", 1)[1]
    if rota == "search.do":
        return "search.html"
    if rota == "show.do":
        return f"show_{parametros['processo.codigo'][0]}.html"
    if rota != "carregarMovimentacoesAjax.do":
        raise RuntimeError(f"rota inesperada no cposg: {rota}")
    codigo = parametros["cdProcesso"][0]
    paginas[codigo] += 1
    return f"movimentacoes_{codigo}_{paginas[codigo] - 1}.html"


def _letra(letra: str) -> str:
    """O padrão de ``letra``, também como entidade HTML, pelo nome ou pelo número."""
    formas = {letra, letra.lower(), letra.upper()}
    entidades = {f"&{codepoint2name[ord(f)]};" for f in formas if len(f) == 1 and ord(f) in codepoint2name}
    entidades |= {f"&#{ord(f)};" for f in formas if len(f) == 1 and not f.isascii()}
    return "(?:" + "|".join(map(re.escape, sorted(formas | entidades))) + ")"


def trocar_nomes(texto: str, nomes: Iterable[str]) -> str:
    """``texto`` com cada um dos ``nomes`` trocado por um fictício, em qualquer caixa e espaçamento.

    O eSAJ escreve o acento como letra ou como entidade HTML (``&eacute;``), na mesma página.
    """
    unicos = {nome.casefold(): nome for nome in nomes}.values()
    # Do maior para o menor: um nome pode ser o começo de outro.
    for numero, nome in enumerate(sorted(unicos, key=lambda n: (-len(n), n)), start=1):
        padrao = r"(?:\s|&nbsp;)+".join("".join(map(_letra, palavra)) for palavra in nome.split())
        texto = re.sub(padrao, f"Pessoa Ficticia {numero}", texto, flags=re.IGNORECASE)
    return texto


def capture_cposg_samples(tribunal: str, cnj: str, cnj_inexistente: str) -> None:
    """Grava os samples do ``cposg`` de ``tribunal`` (ver o módulo), com os pedidos que o próprio raspador faz.

    Raises:
        RuntimeError: O 2º grau não tem ``cnj``, ou tem ``cnj_inexistente``; nada é gravado.
    """
    scraper = jus.scraper(tribunal)
    with tempfile.TemporaryDirectory() as pasta:
        with respostas_da_sessao(scraper.session) as respostas:
            falhas = scraper.cposg_download(cnj, diretorio=pasta)
        if falhas:
            raise RuntimeError(f"[{tribunal}] {falhas}")
        nomes = [parte["nome"] for partes in scraper.cposg_parse(Path(pasta))["partes"] for parte in partes]
        with respostas_da_sessao(scraper.session) as sem_processo:
            falhas = scraper.cposg_download(cnj_inexistente, diretorio=pasta)
        if set(falhas.values()) != {"nao_encontrado"}:
            raise RuntimeError(f"[{tribunal}] {cnj_inexistente}: esperava nao_encontrado, veio {falhas}")

    dest = samples_dir_for(tribunal, "cposg")
    paginas: Counter[str] = Counter()
    with gravacao_conjunta():
        for resposta in respostas:
            nome = _nome_do_sample(resposta, paginas)
            dump(dest / nome, trocar_nomes(resposta.content.decode("utf-8"), nomes).encode("utf-8"))
        dump(dest / "search_sem_informacoes.html", sem_processo[0].content)
    logger.info("[%s] cposg %s: %s páginas", tribunal, cnj, len(respostas))
