"""Captura os samples do STM: cjsg, modais, processos, movimentações, sessões e pautas.

Da raiz do repositório, de um IP que o WAF do portal aceite (em 16/11/2026
ele recusou um IP de datacenter fora do Brasil e aceitou um IP residencial
brasileiro)::

    python -m tests.fixtures.capture.stm                      # todos os cenários
    python -m tests.fixtures.capture.stm avancada_datas.html  # só os arquivos pedidos

Grava as respostas cruas em ``tests/stm/samples/cjsg/``, ``tests/stm/samples/modais/``,
``tests/stm/samples/processos/``, ``tests/stm/samples/movimentacoes/``, ``sessoes/``, ``pautas/`` e
``inteiro_teor/``.
``waf_rejected.html`` não sai daqui: é a página que o WAF devolve a um IP recusado. O eproc de 2º grau não
fica atrás do WAF, e os cenários dele vão primeiro: de um IP recusado, eles são gravados antes de o WAF
parar a captura.
"""
import logging
import sys
import time
from html import escape
from typing import Any

from lxml import html as lxml_html

import juscraper as jus
from juscraper.core.download import tem_cabecalho_pdf
from juscraper.courts.stm.download import (
    BASE_URL,
    build_cjsg_params,
    build_modal_params,
    conferir_bloqueio,
    params_do_catalogo,
)
from juscraper.courts.stm.listar_processos_download import build_processos_params
from juscraper.courts.stm.listar_sessoes_parse import EPROC_URL
from juscraper.courts.stm.modais import MODAL_URL as MODAL_DO_ACORDAO_URL
from juscraper.courts.stm.movimentacoes_download import MODAL_URL
from juscraper.courts.stm.movimentacoes_parse import ler_movimentacoes
from juscraper.courts.stm.sessoes_download import ACAO_PAUTA, ACAO_SESSOES, build_pauta_data, build_sessoes_data

from ._util import dump, samples_dir_for

# Cada cenário: arquivo de destino, termo pesquisado, página e os demais
# argumentos de ``build_cjsg_params``.
CENARIOS: list[tuple[str, str, int, dict[str, Any]]] = [
    ("results_normal_page_01.html", '"corrupção ativa"', 1, {}),
    ("results_normal_page_02.html", '"corrupção ativa"', 2, {}),
    ("results_normal_page_03.html", '"corrupção ativa"', 3, {}),
    ("single_page.html", "0000088-44.2014.7.07.0007", 1, {"buscar_em": "numero"}),
    ("no_results.html", "juscraper_probe_zero_hits_xyzqwe", 1, {}),
    # Ementa com os códigos do windows-1252 como controles C1 (U+0093, U+0094, U+0096).
    ("controles_c1.html", "7000481-16.2021.7.00.0000", 1, {"buscar_em": "numero"}),
    # Pesquisa avançada: intervalo de data de julgamento, sem termo.
    (
        "avancada_datas.html",
        "",
        1,
        {
            "datas": {"data_julgamento_inicio": "2010-01-01", "data_julgamento_fim": "2022-06-08"},
            "relator": "CLAUDIO PORTUGAL DE VIVEIROS",
        },
    ),
    # Acórdão cujo painel só tem o botão de indexação (coleta de 05/12/2026).
    ("modais_so_indexacao.html", "0000151-51.2015.7.00.0000", 1, {"buscar_em": "numero"}),
]

# Modais: arquivo de destino, ``id_documento`` e tipo. Os três primeiros são
# do acórdão de ``single_page.html``; os demais vêm da coleta de 05/12/2026.
MODAIS: list[tuple[str, str, str]] = [
    ("modais/referencia_legislativa.html", "fde435a51e657229ddd7f670b2a704e3", "referencia_legislativa"),
    ("modais/notas.html", "fde435a51e657229ddd7f670b2a704e3", "notas"),
    ("modais/thesaurus.html", "fde435a51e657229ddd7f670b2a704e3", "thesaurus"),
    # Botão de notas no painel, modal só com tabulações (7000782-21.2025.7.00.0000).
    ("modais/notas_vazio.html", "00a29c68e4e2bb49470a658c15b12c02", "notas"),
    # Acórdão sem o botão de notas: o portal responde sem corpo.
    ("modais/notas_ausente.html", "0005e6ecf99453537a4916ce814ccadd", "notas"),
    # Aspas do windows-1252 como controles C1 (7000193-34.2022.7.00.0000).
    ("modais/referencia_legislativa_c1.html", "0194b2f138c49034dbff62434598e666", "referencia_legislativa"),
]

# Busca de processos: arquivo em ``processos/``, número pesquisado, página e
# os filtros de ``build_processos_params``. O órgão e o meio dos dois
# primeiros somavam 214 processos em 05/12/2026: duas páginas, a primeira cheia.
_AER_FISICO = {"orgao": "1ª AUDITORIA(AER) DA 1ª CJM", "meio": "FÍSICO"}
CENARIOS_PROCESSOS: list[tuple[str, str, int, dict[str, Any]]] = [
    ("processos/results_normal_page_01.html", "", 1, _AER_FISICO),
    ("processos/results_normal_page_02.html", "", 2, _AER_FISICO),
    # Eletrônicos de uma Auditoria (8 processos): assuntos, representantes e o link do eproc.
    ("processos/single_page.html", "", 1, {"orgao": "CARTÓRIO DO JUÍZO DAS GARANTIAS NA AUDITORIA DA 4ª CJM"}),
    # O mesmo número em três classes.
    ("processos/por_numero.html", "0000002-80.2014.7.10.0010", 1, {}),
    # Processo do STM, com relator e revisor.
    ("processos/stm_relator.html", "7000374-06.2020.7.00.0000", 1, {}),
    ("processos/no_results.html", "9999999-99.9999.9.99.9999", 1, {}),
    # Partes com mojibake (UTF-8 gravado como windows-1252): "1Âº SGT", "ROGÃ©RIO".
    ("processos/mojibake.html", "0000101-87.2014.7.02.0102", 1, {}),
    # Mojibake cujo segundo byte é um controle C1 cru: "GALVÃ\x83O".
    ("processos/mojibake_c1.html", "0000054-45.2016.7.02.0102", 1, {}),
    # Aspas do windows-1252 como controles C1 soltos, fora de um par de mojibake ("ALÍNEA \x93D\x94").
    ("processos/controles_c1.html", "0000053-73.2010.7.01.0401", 1, {}),
]

# Os menus "Filtrar por" de cada aba, sem o resto da página (:func:`so_os_menus`).
CENARIOS_OPCOES: list[tuple[str, dict[str, str]]] = [
    ("opcoes.html", params_do_catalogo(build_cjsg_params("*"))),
    ("processos/opcoes.html", params_do_catalogo(build_processos_params(""))),
]

# Movimentações de processos físicos: arquivo em ``movimentacoes/`` e o ``id_processo``.
CENARIOS_MOVIMENTACOES: list[tuple[str, str]] = [
    # 47 movimentações, duas com o link do documento e sem complemento.
    ("movimentacoes/com_documento.html", "a7fc40acdc77117f9b4b94aad657d928"),
    # Complemento com quebras de linha (<br/>) seguido do link do documento.
    ("movimentacoes/complemento_e_documento.html", "6311bbae5cc48a9c47d54d1cd860e405"),
    # Complemento com "<" e ">" soltos ("<<MPM>>"), que um parser de HTML tomaria por tag.
    ("movimentacoes/sinais_soltos.html", "d8927820fa9da84109420f51ae00df41"),
    # Processo da segunda página de ``processos/results_normal_page_02.html``.
    ("movimentacoes/da_busca_de_processos.html", "f4e3311f31de48c957f56553e2899029"),
    # Resposta vazia nas duas rodadas da coleta de 05/12/2026.
    ("movimentacoes/vazio.html", "711353f21c4f5720aa2e6e192358e9e8"),
    # Mojibake em uma e em duas camadas ("OfÃ\xadcio", "DecisÃ\x83Â£o").
    ("movimentacoes/mojibake.html", "4f10fc44959c2538eb047cd5e78f085a"),
    # Aspas do windows-1252 como controles C1 soltos, do processo de ``processos/controles_c1.html``.
    ("movimentacoes/controles_c1.html", "97c7a02d8f659688f60d4955e9b12f8d"),
]


# Sessão de julgamento com 38 processos pautados, a maior da coleta de 05/12/2026.
_SESSAO_GRANDE = "721758561837668016358601900343"

#: Resultados por página dos samples: menos que o padrão do raspador, para o arquivo ficar pequeno.
TAMANHO_DA_PAGINA = 100


def _sessoes(pagina: int, inicio: str | None, fim: str | None) -> dict[str, Any]:
    paginacao = {"start": (pagina - 1) * TAMANHO_DA_PAGINA, "length": TAMANHO_DA_PAGINA}
    return build_sessoes_data(pagina, inicio, fim) | paginacao


def _busca(pesquisa: str, pagina: int, filtros: dict[str, Any]) -> dict[str, str]:
    paginacao = {"start": str((pagina - 1) * TAMANHO_DA_PAGINA), "rows": str(TAMANHO_DA_PAGINA)}
    return build_cjsg_params(pesquisa, pagina, **filtros) | paginacao


# Cenários do eproc de 2º grau: pasta e arquivo de destino, ação e formulário.
CENARIOS_EPROC: list[tuple[str, str, str, dict[str, Any]]] = [
    # Sem filtro de data: as 304 sessões de 06/12/2026, em 4 páginas de 100.
    ("sessoes", "todas_pagina_01.json", ACAO_SESSOES, _sessoes(1, None, None)),
    ("sessoes", "todas_pagina_04.json", ACAO_SESSOES, _sessoes(4, None, None)),
    ("sessoes", "primeiro_trimestre_2024.json", ACAO_SESSOES, _sessoes(1, "01/01/2024", "31/03/2024")),
    ("sessoes", "sem_sessoes.json", ACAO_SESSOES, _sessoes(1, "01/01/2010", "31/12/2010")),
    # O erro do eproc: HTTP 200 com XML no lugar do JSON.
    ("sessoes", "erro_data.xml", ACAO_SESSOES, _sessoes(1, "99/99/2024", None)),
    ("pautas", "pauta_38_processos.json", ACAO_PAUTA, build_pauta_data(_SESSAO_GRANDE, 0)),
    ("pautas", "sessao_desconhecida.json", ACAO_PAUTA, build_pauta_data("9" * 30, 0)),
]


# Inteiro teor no visualizador do eproc: arquivo em ``inteiro_teor/`` e o ``uuid`` do acórdão.
CENARIOS_INTEIRO_TEOR: list[tuple[str, str]] = [
    # O PDF de 35 KB, o menor de 25 acórdãos de ``cjsg/results_normal_page_02.html`` (07/12/2026).
    ("pdf_eproc.pdf", "59d95a635ec4b5b7aea31fa03ece58608efb981cb2dbb2e211460fec04a5e0cf"),
    # ``uuid`` que não existe: HTTP 200, ``text/html`` e "Documento não encontrado", sem PDF.
    ("documento_nao_encontrado.html", "0" * 64),
]


def so_os_menus(raw: bytes) -> bytes:
    """A página só com os links dos menus "Filtrar por", e deles só o ``href``, como veio: inteira, passa de 1 MB."""
    doc = lxml_html.document_fromstring(raw, parser=lxml_html.HTMLParser(encoding="utf-8"))
    links = [link.get("href") or "" for link in doc.cssselect("ul.dropdown-menu a[href]")]
    itens = "\n".join(f'<li><a href="{escape(link)}"></a></li>' for link in links if "&fq_" in link)
    return (
        '<!DOCTYPE html>\n<html><head><meta charset="utf-8"></head><body><ul class="dropdown-menu">\n'
        f"{itens}\n</ul></body></html>\n"
    ).encode()


def _capturar_inteiro_teor(session: Any, pedidos: set[str]) -> None:
    """Grava as respostas do visualizador do eproc em ``inteiro_teor/``, sem o WAF do portal."""
    for arquivo, uuid in CENARIOS_INTEIRO_TEOR:
        if pedidos and arquivo not in pedidos:
            continue
        time.sleep(1)
        resposta = session.get(EPROC_URL, params={"acao": "visualizar_acordao", "uuid": uuid}, timeout=60)
        resposta.raise_for_status()
        if tem_cabecalho_pdf(resposta.content) != arquivo.endswith(".pdf"):
            raise RuntimeError(f"inteiro_teor/{arquivo}: a resposta mudou ({resposta.content[:60]!r})")
        dump(samples_dir_for("stm", "inteiro_teor") / arquivo, resposta.content)


def main() -> None:
    """Captura os samples do STM com a sessão do raspador, conferindo cada resposta como o raspador."""
    todos = [
        (arquivo, BASE_URL, _busca(pesquisa, pagina, filtros))
        for arquivo, pesquisa, pagina, filtros in CENARIOS
    ]
    todos += [
        (arquivo, BASE_URL, build_processos_params(pesquisa, pagina, **filtros))
        for arquivo, pesquisa, pagina, filtros in CENARIOS_PROCESSOS
    ]
    todos += [(arquivo, BASE_URL, params) for arquivo, params in CENARIOS_OPCOES]
    todos += [
        (arquivo, MODAL_DO_ACORDAO_URL, build_modal_params("jurisprudencia", i, tipo)) for arquivo, i, tipo in MODAIS
    ]
    todos += [
        (arquivo, MODAL_URL, build_modal_params("feitos", i, "movimentacoes")) for arquivo, i in CENARIOS_MOVIMENTACOES
    ]
    pedidos = set(sys.argv[1:])
    conhecidos = {arquivo for arquivo, _, _ in todos} | {arquivo for _, arquivo, _, _ in CENARIOS_EPROC}
    conhecidos |= {arquivo for arquivo, _ in CENARIOS_INTEIRO_TEOR}
    if desconhecidos := pedidos - conhecidos:
        raise SystemExit(f"Cenário desconhecido: {sorted(desconhecidos)}")
    session = jus.scraper("stm").session
    _capturar_inteiro_teor(session, pedidos)
    for pasta, arquivo, acao, dados in CENARIOS_EPROC:
        if pedidos and arquivo not in pedidos:
            continue
        time.sleep(1)
        resposta = session.post(
            EPROC_URL, params={"acao": acao}, data=dados, headers={"X-Requested-With": "XMLHttpRequest"}, timeout=60
        )
        resposta.raise_for_status()
        dump(samples_dir_for("stm", pasta) / arquivo, resposta.content)
    cenarios = [(arquivo, url, params) for arquivo, url, params in todos if not pedidos or arquivo in pedidos]
    dest = samples_dir_for("stm", "cjsg")
    for i, (arquivo, url, params) in enumerate(cenarios):
        if i:
            time.sleep(3)
        resposta = session.get(url, params=params, timeout=90)
        resposta.raise_for_status()
        conferir_bloqueio(resposta)
        if url == MODAL_URL:
            ler_movimentacoes(resposta.text, id_processo=params["uuid"])
        # Os de modais, de processos e de movimentações vão para pastas irmãs de ``samples/cjsg/``.
        corpo = so_os_menus(resposta.content) if arquivo.endswith("opcoes.html") else resposta.content
        dump(dest.parent / arquivo if "/" in arquivo else dest / arquivo, corpo)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
