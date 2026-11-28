"""A página do processo no eSAJ do TJSP, conferida antes de ser gravada (``cpopg`` e ``cposg``).

O ``show.do``, e a busca que cai direto no processo, respondem 200 também
com a página de erro ("Não foi possível executar esta operação"), o
formulário de busca e a sessão expirada. Gravada, essa página leria como
processo sem partes nem movimentações. A página do processo, nos dois graus,
traz o cabeçalho ``.unj-entity-header``; as outras, não.
"""
from __future__ import annotations

import re

from ...utils.pagination import PaginaEsperada, exigir_pagina

_MOTIVO = "falta o cabeçalho do processo (.unj-entity-header), e a resposta seria gravada como processo vazio"
# Uma busca no HTML bruto basta para achar a classe: a página tem centenas de KB.
_CABECALHO_DO_PROCESSO = re.compile(r"""class=["'][^"']*\bunj-entity-header\b""")


def exigir_pagina_do_processo(html: str, grau: str, *, url: str | None = None) -> str:
    """Devolve ``html`` se é a página de um processo; senão levanta ``PaginaInesperadaError``.

    Args:
        html: A resposta do ``show.do`` ou da busca que abriu o processo.
        grau: ``"cpopg"`` ou ``"cposg"``, para a mensagem.
        url: Endereço da resposta, para a mensagem.

    Raises:
        PaginaInesperadaError: Quando a resposta não traz o cabeçalho do
            processo. Herda de ``ValueError``: no ``cpopg``, a busca é
            refeita como na falha de rede.
    """
    esperada = PaginaEsperada("TJSP", f"{grau} show.do", _CABECALHO_DO_PROCESSO.search, "a página do processo", _MOTIVO)
    return exigir_pagina(html, esperada, url=url)
