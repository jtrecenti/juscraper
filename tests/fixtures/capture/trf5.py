"""Captura os samples do ``cpopg`` do TRF5 (PJe de 1º grau) no ar.

Rodar da raiz do repositório::

    uv run python -m tests.fixtures.capture.trf5

Grava em ``tests/trf5/samples/cpopg/`` ``form_initial.html``,
``search_one_result.html``, ``detail_normal.html``, ``search_no_results.html``,
``detail_paginated.html`` e ``movs_page_2.html`` (o detalhe com o paginador e
a página 2 dele, da mesma consulta), e as páginas que o PJe devolve com HTTP
200 no lugar da pedida: ``search_sessao_expirada.html`` e
``movs_page_sessao_expirada.html`` (o redirecionamento Ajax para o login,
pedidos numa sessão sem o cookie do formulário) e
``detail_acesso_negado.html`` (o detalhe com um token ``ca`` que não é de
nenhuma busca).

Os arquivos saem do ``cpopg_download`` de :class:`TRF5Scraper`, o fluxo de
produção, por um hook de resposta na sessão: se o TRF5 deixar de aceitar o que
o raspador manda, este script quebra antes, em vez de gravar samples velhos.
Os bytes são gravados como vieram, sem decodificar, e só depois de
conferidas todas as respostas.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from urllib.parse import parse_qsl

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._trf.download import (
    DETAIL_PATH,
    LISTVIEW_PATH,
    MOVIMENTACOES,
    SessaoExpiradaError,
    conferir,
    fetch_detail,
    fetch_movs_page,
    paginacao_da_tabela,
    submit_search,
)
from juscraper.courts.trf5.client import TRF5Scraper

from ._util import dump, respostas_da_sessao, respostas_do_cpopg, rotas, samples_dir_for

logger = logging.getLogger(__name__)

# CNJ com um único resultado, de data/amostra_jf_primeiro_grau.csv: CEJUSC
# Maceió (AL).
FOUND_CNJ = "00584573120254058000"

# Execução fiscal da ANP contra uma pessoa jurídica (posto de combustível),
# na Seção Judiciária de Pernambuco: processo público, sem pessoa física nas
# partes, com 16 a 30 movimentações (uma página extra no paginador do
# Richfaces, de 15 linhas) e documentos numa página só. Achado em 27/11/2026
# sondando CNJs vizinhos no PJe.
PAGINATED_CNJ = "08102157820254058300"

# CNJ com a forma de um processo do TRF5, para passar pela máscara do
# formulário; a busca volta sem token ``ca``.
MISSING_CNJ = "00000000020994050000"

# Token ``ca`` no formato dos verdadeiros (48 dígitos hexadecimais) que não
# vem de nenhuma busca: o detalhe responde "Acesso negado!", como com o token
# vencido.
CA_INEXISTENTE = "0" * 48


def capturar_consulta() -> dict[str, bytes]:
    """Formulário, buscas, detalhe e página 2 de movimentações, pelo ``cpopg_download`` do raspador."""
    scraper = TRF5Scraper(sleep_time=0.5)
    listview = scraper.BASE_URL + LISTVIEW_PATH
    detalhe = scraper.BASE_URL + DETAIL_PATH

    html, respostas = respostas_do_cpopg(scraper, FOUND_CNJ)
    # Sem página extra de movimentações ou documentos: o contrato só registra estas três.
    esperado = [f"GET {listview}", f"POST {listview}", f"GET {detalhe}"]
    obtidas = rotas(respostas)
    if html is None or obtidas != esperado:
        raise RuntimeError(
            f"[trf5] {FOUND_CNJ}: esperava formulário, busca e detalhe numa página só, "
            f"veio {obtidas} (processo arquivado, em segredo ou grande demais?)"
        )
    nomes = ("form_initial.html", "search_one_result.html", "detail_normal.html")
    arquivos = {nome: resp.content for nome, resp in zip(nomes, respostas, strict=True)}

    # Sem token ``ca``, o download para na busca: só um POST.
    _, respostas = respostas_do_cpopg(scraper, MISSING_CNJ)
    obtidas = rotas(respostas)
    if obtidas != [f"POST {listview}"]:
        raise RuntimeError(f"[trf5] {MISSING_CNJ}: esperava uma busca sem resultado, veio {obtidas}")
    arquivos["search_no_results.html"] = respostas[0].content

    # Mais de 15 movimentações: o detalhe pede a página 2 num POST do Richfaces.
    _, respostas = respostas_do_cpopg(scraper, PAGINATED_CNJ)
    obtidas = rotas(respostas)
    if obtidas != [f"POST {listview}", f"GET {detalhe}", f"POST {detalhe}"]:
        raise RuntimeError(
            f"[trf5] {PAGINATED_CNJ}: esperava busca, detalhe e uma página extra de movimentações, "
            f"veio {obtidas} (o processo ganhou movimentações ou documentos?)"
        )
    arquivos["detail_paginated.html"] = respostas[1].content
    arquivos["movs_page_2.html"] = respostas[2].content
    return arquivos


def _resposta_recusada(
    scraper: TRF5Scraper,
    nome: str,
    chamar: Callable[[], object],
    erro: type[PaginaInesperadaError] = PaginaInesperadaError,
) -> bytes:
    """A resposta que ``chamar`` recebe, que o raspador precisa recusar com ``erro``."""
    with respostas_da_sessao(scraper.session) as respostas:
        try:
            chamar()
        except erro:
            pass
        else:
            raise RuntimeError(f"[trf5] {nome}: o raspador aceitou a resposta, que devia ser recusada")
    if len(respostas) != 1 or respostas[0].status_code != 200:
        raise RuntimeError(f"[trf5] {nome}: esperava uma resposta HTTP 200, veio {[r.status_code for r in respostas]}")
    return respostas[0].content


def capturar_paginas_de_erro(detail_paginated: str) -> dict[str, bytes]:
    """O que o PJe responde com HTTP 200 no lugar da busca, do detalhe e da página 2 das movimentações."""
    com_sessao = TRF5Scraper(sleep_time=0.5)
    # A busca do raspador, que na sessão dele volta sem resultado, é repetida sem a sessão.
    _, respostas = respostas_do_cpopg(com_sessao, MISSING_CNJ)
    payload = dict(parse_qsl(str(respostas[-1].request.body)))
    # Uma sessão que não pediu o formulário é, para o PJe, uma sessão expirada.
    sem_sessao = TRF5Scraper(sleep_time=0.5)
    paginacao = paginacao_da_tabela(detail_paginated, MOVIMENTACOES, "TRF5")
    paginador = paginacao.paginador if paginacao else None
    if paginador is None:
        raise RuntimeError(f"[trf5] {PAGINATED_CNJ}: o detalhe veio sem o paginador das movimentações")
    return {
        "search_sessao_expirada.html": _resposta_recusada(
            sem_sessao,
            "busca sem sessão",
            lambda: submit_search(sem_sessao, sem_sessao.BASE_URL, payload),
            SessaoExpiradaError,
        ),
        "detail_acesso_negado.html": _resposta_recusada(
            com_sessao,
            "detalhe com ca inexistente",
            lambda: fetch_detail(com_sessao, com_sessao.BASE_URL, CA_INEXISTENTE),
        ),
        "movs_page_sessao_expirada.html": _resposta_recusada(
            sem_sessao,
            "página 2 sem sessão",
            lambda: conferir(
                fetch_movs_page(sem_sessao, sem_sessao.BASE_URL, paginador, 2, CA_INEXISTENTE),
                MOVIMENTACOES.pagina,
                "TRF5",
            ),
            SessaoExpiradaError,
        ),
    }


def main() -> None:
    """Grava os samples do ``cpopg`` do TRF5, só depois de conferir todas as respostas."""
    dest = samples_dir_for("trf5", "cpopg")
    arquivos = capturar_consulta()
    arquivos |= capturar_paginas_de_erro(arquivos["detail_paginated.html"].decode("latin-1"))
    for nome, conteudo in arquivos.items():
        dump(dest / nome, conteudo)
        logger.info("[trf5] cpopg/%s (%d bytes)", nome, len(conteudo))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
