"""A página do processo e as de movimentações do eSAJ, conferidas antes de lidas ou gravadas.

O ``show.do``, a busca que cai direto no processo e o
``carregarMovimentacoesAjax.do`` respondem 200 também com a página de erro
("Não foi possível executar esta operação"), o formulário de busca e a sessão
expirada. Lida ou gravada, essa página daria processo sem partes nem
movimentações. As conferências daqui servem ao cpopg e ao cposg do TJSP e ao
acórdão por processo (TJAC e TJSP), e levantam ``PaginaInesperadaError``
(:func:`~juscraper.utils.pagination.exigir_pagina`).
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from ...utils import safe_path_component
from ...utils.pagination import PaginaEsperada

# A página do processo, nos dois graus, traz o cabeçalho ``.unj-entity-header``;
# a de erro, o formulário e as páginas da pasta digital, não. Uma busca no HTML
# bruto basta para achar a classe: a página tem centenas de KB.
_CABECALHO_DO_PROCESSO = re.compile(r"""class=["'][^"']*\bunj-entity-header\b""")
_LIDA_COMO_VAZIA = "lida, a resposta seria um processo sem partes nem movimentações"
# A primeira página de movimentações traz a tabela; as seguintes, a linha de
# metadados. Busca no HTML bruto: a página ainda é parseada por quem a lê.
_MARCAS_DE_MOVIMENTACOES = {
    marca: re.compile(rf"""id=["']{marca}["']""") for marca in ("tabelaMovimentacoesAjax", "metaPaginaMovimentacoes")
}


def parse_cd_processo(html: str) -> str | None:
    """``cdProcesso`` da página de um processo, ou ``None`` quando ela não o traz."""
    entrada = BeautifulSoup(html, "html.parser").find("input", {"name": "cdProcesso"})
    valor = entrada.get("value") if entrada is not None else None
    return safe_path_component(valor, field="cdProcesso") if valor else None


def pagina_do_processo(tribunal: str, etapa: str, cd_processo: str | None = None) -> PaginaEsperada:
    """A página de um processo, reconhecida pelo cabeçalho ``.unj-entity-header``.

    Args:
        tribunal: Sigla do tribunal, para a mensagem.
        etapa: O pedido que abriu a página (``"cposg show.do"``).
        cd_processo: Quando dado, a página também precisa trazer esse
            ``cdProcesso`` no ``input[name=cdProcesso]``, o que confere que é o
            processo pedido. O cpopg do TJSP não traz esse campo.
    """
    falta = "o cabeçalho do processo (.unj-entity-header)" + (f" ou o cdProcesso {cd_processo}" if cd_processo else "")
    return PaginaEsperada(
        tribunal,
        etapa,
        lambda html: _CABECALHO_DO_PROCESSO.search(html)
        and (cd_processo is None or parse_cd_processo(html) == cd_processo),
        f"a página do processo {cd_processo}" if cd_processo else "a página do processo",
        f"falta {falta}; {_LIDA_COMO_VAZIA}",
    )


def pagina_de_movimentacoes(tribunal: str, etapa: str, numero: int) -> PaginaEsperada:
    """A página ``numero`` do ``carregarMovimentacoesAjax.do`` do cposg.

    A primeira traz a tabela ``#tabelaMovimentacoesAjax``; as seguintes, a
    linha oculta ``#metaPaginaMovimentacoes``. A resposta sem elas, lida, daria
    processo sem movimentações ou com a lista cortada. A página do processo
    também é recusada: depois de "Exibir movimentações" ela traz a mesma
    tabela, mas no lugar do fragmento repetiria o processo.
    """
    marca = "metaPaginaMovimentacoes" if numero > 1 else "tabelaMovimentacoesAjax"
    padrao = _MARCAS_DE_MOVIMENTACOES[marca]
    return PaginaEsperada(
        tribunal,
        etapa,
        lambda html: padrao.search(html) and not _CABECALHO_DO_PROCESSO.search(html),
        "a lista de movimentações",
        f"a página {numero} veio sem #{marca}, ou é a página do processo",
    )
