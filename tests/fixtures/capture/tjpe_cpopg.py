"""Captura os samples do ``cpopg`` e do ``vinculos`` do TJPE (PJe de 1º grau, atrás do AWS WAF).

Rodar da raiz do repositório, com o extra ``navegador`` (o Playwright resolve o
desafio quando ele aparece)::

    uv sync --extra dev --extra navegador
    uv run playwright install chromium
    uv run python -m tests.fixtures.capture.tjpe_cpopg [cpopg] [vinculos] [outros]

Sem argumento, captura os três.

Os arquivos gravados em ``tests/tjpe/samples/cpopg/`` e o que muda entre
capturas estão no README desta pasta (seção "TJPE cpopg").

Formulário, buscas e detalhe saem do ``cpopg_download`` de
:class:`TJPEConsultaPublicaScraper`, o fluxo de produção, por um hook de
resposta na sessão: se o TJPE deixar de aceitar o que o raspador manda, este
script quebra antes. Quando o WAF desafia, o raspador obtém o cookie pelo
Playwright e repete a requisição, e o arquivo guarda só a resposta repetida,
com os bytes como vieram. O desafio em si (``waf_challenge.html``) vem de um
cliente de linha de comando, que o WAF costuma desafiar; quando ele deixa
passar, o script mantém o sample gravado (ver :func:`capturar_desafio`). As
chaves ``key``, ``iv`` e ``context`` mudam a cada resposta e não identificam
ninguém. ``detail_paginated.html`` e ``movs_page_2.html`` são
o detalhe com o paginador das movimentações e a página 2 dele, da mesma
consulta. Nada é gravado antes de todas as respostas serem conferidas.
"""
from __future__ import annotations

import logging
import sys

import requests

from juscraper.common.cnj import format_cnj
from juscraper.core.waf import eh_desafio_waf
from juscraper.courts._trf.download import (
    DETAIL_PATH,
    DOCUMENTOS,
    FORMULARIO,
    LISTVIEW_PATH,
    MOVIMENTACOES,
    OUTROS_INTERESSADOS,
    MovsPagination,
    ca_da_busca,
    com_paginas_extras,
    conferir,
    extract_documento_urls,
    fetch_detail,
    linhas_da_tabela,
)
from juscraper.courts.tjpe.consulta_publica import TJPEConsultaPublicaScraper

from ._pje_vinculos import capturar_vinculos
from ._util import (
    capturar_busca_sem_resultado,
    capturar_paginado,
    capturar_paginas_de_erro,
    capturar_pecas,
    dump_juntos,
    respostas_da_sessao,
    respostas_do_cpopg,
    rotas,
    samples_dir_for,
)

logger = logging.getLogger(__name__)

# Execução fiscal do Município do Cabo de Santo Agostinho contra uma pessoa
# jurídica (sociedade limitada): processo público, sem pessoa física nas
# partes, arquivado definitivamente, com até 15 movimentações e dois
# documentos visíveis sem login (as execuções com mais documentos tinham CPF
# nas partes).
FOUND_CNJ = "00147006920218172370"

# Execução fiscal do Município do Recife contra uma pessoa jurídica (sociedade
# limitada), arquivada definitivamente: processo público, sem pessoa física
# nas partes, com 16 movimentações (15 na página 1 e uma na página extra do
# paginador do Richfaces) e 4 documentos numa página só; os contratos contam
# com esses números. Achado em 29/11/2026 sondando CNJs vizinhos no PJe.
PAGINATED_CNJ = "00450700820208172001"
CONTAGENS_DO_PAGINADO = ((MOVIMENTACOES, 16), (DOCUMENTOS, 4))

# CNJ com a forma de um processo do TJPE (segmento 8, tribunal 17) e ano 2099,
# para passar pela máscara do formulário; a busca volta sem token ``ca``.
MISSING_CNJ = "00000000020998170001"

# Execução de título extrajudicial de um banco contra uma empresa e os embargos dela, cujo detalhe traz o número
# da execução em "Processo referência".
PRINCIPAL_CNJ = "0000700-22.2024.8.17.3320"
DERIVADO_CNJ = "0000001-94.2025.8.17.3320"

# Processo com 344 pessoas no polo passivo e 13 outros interessados (26/12/2026).
OUTROS_CNJ = "0025498-92.2023.8.17.3090"

# Cliente sem cara de navegador que pede HTML: o WAF costuma desafiar, mas nem
# sempre (HTTP 200 em 26/11 e 30/11/2026). Só estes dois cabeçalhos; com os
# padrões do ``requests`` (``Accept-Encoding``, ``Connection``) o WAF deixa
# passar.
HEADERS_DESAFIO = {"User-Agent": "curl/8.7.1", "Accept": "text/html"}


def capturar_desafio() -> dict[str, bytes]:
    """``waf_challenge.html``, a página de desafio do WAF do TJPE; vazio quando o WAF deixa passar.

    Se o WAF responder o formulário com HTTP 200, avisa e não devolve nada: o
    ``waf_challenge.html`` gravado fica como está.

    Raises:
        PaginaInesperadaError: HTTP 200 com outra página que não o formulário.
        RuntimeError: Qualquer outro status, ou HTTP 202 sem o desafio.
    """
    url = TJPEConsultaPublicaScraper.BASE_URL + LISTVIEW_PATH
    session = requests.Session()
    session.headers.clear()
    session.headers.update(HEADERS_DESAFIO)
    resp = session.get(url, timeout=30)
    if resp.status_code == 202 and eh_desafio_waf(resp):
        return {"waf_challenge.html": resp.content}
    if resp.status_code == 200:
        conferir(resp.text, FORMULARIO, TJPEConsultaPublicaScraper.TRIBUNAL_NAME, url=resp.url)
        logger.warning(
            "[tjpe] o WAF não desafiou o cliente de linha de comando (HTTP 200, formulário); "
            "waf_challenge.html fica como está"
        )
        return {}
    raise RuntimeError(f"[tjpe] esperava o desafio do WAF (HTTP 202) em {url}, veio HTTP {resp.status_code} sem ele")


def capturar_consulta(scraper: TJPEConsultaPublicaScraper) -> tuple[dict[str, bytes], MovsPagination, dict[str, str]]:
    """Formulário, buscas, detalhes e página 2 das movimentações, pelo ``cpopg_download``.

    Devolve também o paginador das movimentações e o formulário da busca sem
    resultado, que as páginas de erro repetem sem consultar o portal de novo.
    """
    listview = scraper.BASE_URL + LISTVIEW_PATH
    detalhe = scraper.BASE_URL + DETAIL_PATH

    html, respostas = respostas_do_cpopg(scraper, FOUND_CNJ, descartar=eh_desafio_waf)
    # Sem página extra de movimentações ou documentos: o contrato só registra estas três.
    esperado = [f"GET {listview}", f"POST {listview}", f"GET {detalhe}"]
    obtidas = rotas(respostas)
    if html is None or obtidas != esperado:
        raise RuntimeError(
            f"[tjpe] {FOUND_CNJ}: esperava formulário, busca e detalhe numa página só, "
            f"veio {obtidas} (processo arquivado, em segredo ou grande demais?)"
        )
    n_docs = len(extract_documento_urls(html))
    if n_docs < 2:
        raise RuntimeError(f"[tjpe] {FOUND_CNJ} tem {n_docs} documento(s); o contrato das peças precisa de 2 ou mais")
    nomes = ("form_initial.html", "search_one_result.html", "detail_normal.html")
    arquivos = {nome: resp.content for nome, resp in zip(nomes, respostas, strict=True)}

    # Sem token ``ca``, o download para na busca: só um POST.
    arquivos["search_no_results.html"], busca = capturar_busca_sem_resultado(scraper, MISSING_CNJ, eh_desafio_waf)

    # Mais de 15 movimentações: o detalhe pede a página 2 num POST do Richfaces.
    paginado, paginador = capturar_paginado(scraper, PAGINATED_CNJ, CONTAGENS_DO_PAGINADO, eh_desafio_waf)
    return arquivos | paginado, paginador, busca


def _main_cpopg() -> None:
    """Grava todos os samples do ``cpopg`` do TJPE, só depois de conferir todas as respostas."""
    # O desafio vem antes: logo depois da consulta do raspador, o WAF chegou a
    # deixar o cliente de linha de comando passar (HTTP 200, 26/11/2026).
    desafio = capturar_desafio()
    scraper = TJPEConsultaPublicaScraper(sleep_time=0.5)
    arquivos, paginador, busca = capturar_consulta(scraper)
    detail_normal = arquivos["detail_normal.html"].decode("latin-1")
    # Antes das páginas de erro, com o detalhe pedido por último (o paginado):
    # o ``ca`` das peças vale na sessão que pediu o detalhe.
    arquivos |= capturar_pecas(scraper, arquivos["detail_paginated.html"].decode("latin-1"), eh_desafio_waf)
    arquivos |= capturar_paginas_de_erro(scraper, busca, detail_normal, paginador, eh_desafio_waf)
    arquivos |= desafio
    dest = samples_dir_for("tjpe", "cpopg")
    dump_juntos(dest, arquivos)


def _main_vinculos() -> None:
    """Grava os samples do ``vinculos`` do TJPE, só depois de conferir todas as respostas."""
    scraper = TJPEConsultaPublicaScraper(sleep_time=3)
    arquivos = capturar_vinculos(scraper, PRINCIPAL_CNJ, DERIVADO_CNJ, eh_desafio_waf)
    dump_juntos(samples_dir_for("tjpe", "cpopg"), arquivos)


def _main_outros() -> None:
    """Grava o detalhe de ``OUTROS_CNJ``, com 13 outros interessados, e a página 2 deles.

    Para nesse quadro: o polo passivo e as 1.312 movimentações dele seriam mais de 100 pedidos.
    """
    scraper = TJPEConsultaPublicaScraper(sleep_time=3)
    busca = scraper._buscar(numero=format_cnj(OUTROS_CNJ))  # noqa: SLF001 - a busca de produção, sem o lote
    ca = ca_da_busca(busca, "TJPE")
    if ca is None:
        raise RuntimeError(f"[tjpe] {OUTROS_CNJ}: a busca não achou o processo")
    with respostas_da_sessao(scraper.session) as todas:
        detalhe = fetch_detail(scraper, scraper.BASE_URL, ca)
        scraper.intervalo_entre_pedidos.marcar_pedido()
        completo = com_paginas_extras(scraper, detalhe, OUTROS_INTERESSADOS, ca)
    respostas = [r for r in todas if not eh_desafio_waf(r)]
    pessoas = linhas_da_tabela(completo, OUTROS_INTERESSADOS) or []
    if len(pessoas) != 13 or len(respostas) != 2:
        raise RuntimeError(
            f"[tjpe] {OUTROS_CNJ}: esperava 13 outros interessados em 2 respostas, "
            f"veio {len(pessoas)} em {len(respostas)}"
        )
    nomes = ("detail_outros_interessados.html", "outros_interessados_page_2.html")
    dump_juntos(
        samples_dir_for("tjpe", "cpopg"), {nome: r.content for nome, r in zip(nomes, respostas, strict=True)}
    )


CAPTURAS = {"cpopg": _main_cpopg, "vinculos": _main_vinculos, "outros": _main_outros}


def main(metodos: list[str]) -> None:
    """Grava os samples dos ``metodos`` pedidos, ou de todos."""
    for metodo in metodos or CAPTURAS:
        CAPTURAS[metodo]()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main(sys.argv[1:])
