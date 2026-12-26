"""Captura os samples do ``cpopg`` do TRF5 (PJe de 1º grau) no ar.

Rodar da raiz do repositório::

    uv run python -m tests.fixtures.capture.trf5 [cpopg] [vinculos] [polos]

Sem argumento, captura os três.

Grava em ``tests/trf5/samples/cpopg/`` ``form_initial.html``,
``search_one_result.html``, ``detail_normal.html``, ``search_no_results.html``,
``detail_paginated.html`` e ``movs_page_2.html`` (o detalhe com o paginador e
a página 2 dele, da mesma consulta), e as páginas que o PJe devolve com HTTP
200 no lugar da pedida: ``search_sessao_expirada.html`` e
``movs_page_sessao_expirada.html`` (o redirecionamento Ajax para o login,
pedidos numa sessão sem o cookie do formulário), ``peca_sessao_expirada.html``
(o formulário de busca, aonde a peça pedida nessa sessão chega depois de
passar pelo ``login.seam``) e ``detail_acesso_negado.html`` (o detalhe com um
token ``ca`` que não é de nenhuma busca). Grava também ``peca.html`` (a
primeira peça do processo paginado, pelo visualizador) e ``peca_erro.html``
(a página de erro do PJe, aonde vai a peça com um ``idProcessoDoc`` que não
existe).

O ``vinculos`` grava na mesma pasta ``search_derivados.html``,
``detail_derivado.html`` e ``search_derivados_incompletos.html``. O ``polos`` grava
``detail_polo_paginado.html``, ``polo_ativo_page_2.html`` e ``polo_ativo_page_3.html``.

Os arquivos saem do ``cpopg_download`` de :class:`TRF5Scraper`, o fluxo de
produção, por um hook de resposta na sessão: se o TRF5 deixar de aceitar o que
o raspador manda, este script quebra antes, em vez de gravar samples velhos.
Os bytes são gravados como vieram, sem decodificar, e só depois de
conferidas todas as respostas.
"""
from __future__ import annotations

import logging
import sys

from juscraper.common.cnj import format_cnj
from juscraper.courts._trf.download import (
    DETAIL_PATH,
    DOCUMENTOS,
    LISTVIEW_PATH,
    MOVIMENTACOES,
    POLO_ATIVO,
    MovsPagination,
    ca_da_busca,
    com_paginas_extras,
    fetch_detail,
    linhas_da_tabela,
)
from juscraper.courts.trf5.client import TRF5Scraper

from ._pje_vinculos import capturar_derivados_incompletos, capturar_vinculos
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

# CNJ com um único resultado, de data/amostra_jf_primeiro_grau.csv: CEJUSC
# Maceió (AL).
FOUND_CNJ = "00584573120254058000"

# Execução fiscal da ANP contra uma pessoa jurídica (posto de combustível),
# na Seção Judiciária de Pernambuco: processo público, sem pessoa física nas
# partes, com 16 a 30 movimentações (uma página extra no paginador do
# Richfaces, de 15 linhas) e documentos numa página só. Achado em 27/11/2026
# sondando CNJs vizinhos no PJe. Os contratos contam com 24 movimentações e
# 3 documentos.
PAGINATED_CNJ = "08102157820254058300"
CONTAGENS_DO_PAGINADO = ((MOVIMENTACOES, 24), (DOCUMENTOS, 3))

# CNJ com a forma de um processo do TRF5, para passar pela máscara do
# formulário; a busca volta sem token ``ca``.
MISSING_CNJ = "00000000020994050000"


# Execução fiscal e os embargos dela, cujo detalhe traz o número da execução em "Processo referência".
PRINCIPAL_CNJ = "0801032-05.2019.4.05.8103"
DERIVADO_CNJ = "0031394-13.2025.4.05.8103"

# Ação coletiva cuja busca por processo referência contava 30 processos e mostrava só este (25/12/2026).
INCOMPLETO_CNJ = "0000360-74.1998.4.05.8100"
MOSTRADO_CNJ = "0021304-46.2025.4.05.8102"


def capturar_consulta(scraper: TRF5Scraper) -> tuple[dict[str, bytes], MovsPagination, dict[str, str]]:
    """Formulário, buscas, detalhes e página 2 das movimentações, pelo ``cpopg_download``.

    Devolve também o paginador das movimentações e o formulário da busca sem
    resultado, que as páginas de erro repetem sem consultar o portal de novo.
    """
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
    arquivos["search_no_results.html"], busca = capturar_busca_sem_resultado(scraper, MISSING_CNJ)

    # Mais de 15 movimentações: o detalhe pede a página 2 num POST do Richfaces.
    paginado, paginador = capturar_paginado(scraper, PAGINATED_CNJ, CONTAGENS_DO_PAGINADO)
    return arquivos | paginado, paginador, busca


def _main_cpopg() -> None:
    """Grava os samples do ``cpopg`` do TRF5, só depois de conferir todas as respostas."""
    dest = samples_dir_for("trf5", "cpopg")
    scraper = TRF5Scraper(sleep_time=0.5)
    arquivos, paginador, busca = capturar_consulta(scraper)
    detail_paginated = arquivos["detail_paginated.html"].decode("latin-1")
    # Antes das páginas de erro: o ``ca`` das peças vale na sessão que pediu o detalhe.
    arquivos |= capturar_pecas(scraper, detail_paginated)
    arquivos |= capturar_paginas_de_erro(scraper, busca, detail_paginated, paginador)
    dump_juntos(dest, arquivos)


def _main_vinculos() -> None:
    """Grava os samples do ``vinculos`` do TRF5, só depois de conferir todas as respostas."""
    scraper = TRF5Scraper(sleep_time=3)
    arquivos = capturar_vinculos(scraper, PRINCIPAL_CNJ, DERIVADO_CNJ)
    arquivos["search_derivados_incompletos.html"] = capturar_derivados_incompletos(
        scraper, INCOMPLETO_CNJ, MOSTRADO_CNJ
    )
    dump_juntos(samples_dir_for("trf5", "cpopg"), arquivos)


def _main_polos() -> None:
    """Grava o detalhe de ``INCOMPLETO_CNJ``, com 28 partes no polo ativo, e as páginas 2 e 3 delas.

    Para no polo: as 335 movimentações dele seriam mais 22 pedidos.
    """
    scraper = TRF5Scraper(sleep_time=3)
    busca = scraper._buscar(numero=format_cnj(INCOMPLETO_CNJ))  # noqa: SLF001 - a busca de produção, sem o lote
    ca = ca_da_busca(busca, "TRF5")
    if ca is None:
        raise RuntimeError(f"[trf5] {INCOMPLETO_CNJ}: a busca não achou o processo")
    with respostas_da_sessao(scraper.session) as respostas:
        completo = com_paginas_extras(scraper, fetch_detail(scraper, scraper.BASE_URL, ca), POLO_ATIVO, ca)
    partes = linhas_da_tabela(completo, POLO_ATIVO) or []
    if len(partes) != 28 or len(respostas) != 3:
        raise RuntimeError(f"[trf5] {INCOMPLETO_CNJ}: esperava 28 partes em 3 páginas, veio {len(partes)}")
    nomes = ("detail_polo_paginado.html", "polo_ativo_page_2.html", "polo_ativo_page_3.html")
    dump_juntos(
        samples_dir_for("trf5", "cpopg"), {nome: r.content for nome, r in zip(nomes, respostas, strict=True)}
    )


CAPTURAS = {"cpopg": _main_cpopg, "vinculos": _main_vinculos, "polos": _main_polos}


def main(metodos: list[str]) -> None:
    """Grava os samples dos ``metodos`` pedidos, ou de todos."""
    for metodo in metodos or CAPTURAS:
        CAPTURAS[metodo]()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main(sys.argv[1:])
