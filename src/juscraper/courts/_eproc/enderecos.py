"""Os endereços da pesquisa de jurisprudência do eproc, no ``externo_controlador.php`` de cada portal."""
from __future__ import annotations

_ACAO = "jurisprudencia@jurisprudencia"


def endereco(controlador: str, acao: str) -> str:
    """O endereço de uma ação da pesquisa de jurisprudência, como ``listar_resultados``."""
    return f"{controlador}?acao={_ACAO}/{acao}"


def endereco_da_pagina(controlador: str, pagina: int) -> str:
    """O endereço da busca para a página (1-based): a 1 abre a busca, as seguintes vão pelo AJAX."""
    return endereco(controlador, "ajax_paginar_resultado" if pagina > 1 else "listar_resultados")


def url_do_inteiro_teor(controlador: str, id_jurisprudencia: str) -> str:
    """O endereço do inteiro teor de um documento."""
    return f"{endereco(controlador, 'download_inteiro_teor')}&id_jurisprudencia={id_jurisprudencia}"
