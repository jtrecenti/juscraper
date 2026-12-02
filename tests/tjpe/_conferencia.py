"""Casos de TJPE no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjpe.download import cjsg_download
from juscraper.courts.tjpe.schemas import InputCJSGTJPE
from tests._conferencia import CasoDeConferencia, responder, texto_do_sample, trocar, trocar_o_ultimo

_FORMULARIO = texto_do_sample("tjpe", "cjsg/step_01_consulta.html")
_ESCOLHA = texto_do_sample("tjpe", "cjsg/escolha_janela.html")
_PAGINA_1 = texto_do_sample("tjpe", "cjsg/simples_resultado.html")
_ESCOLHA_UM_DOCUMENTO = texto_do_sample("tjpe", "cjsg/um_documento_escolha.html")


def _baixar(
    *respostas: str, paginas: list[int], escolha: str | None = None, pesquisa: str = "dano moral", **filtros: str
) -> object:
    """O ``cjsg`` (de acórdãos, sem ``filtros``) com ``respostas`` depois da escolha.

    A busca, com os dois tipos marcados, devolve a ``escolha`` (por padrão, a
    de um dia abaixo do teto), e o POST da escolha devolve a página 1.
    """
    inp = InputCJSGTJPE.model_validate({"pesquisa": pesquisa, "paginas": paginas, **filtros})
    pedidos = responder(_FORMULARIO(), escolha or _ESCOLHA(), *respostas)
    return cjsg_download(inp, request_fn=pedidos, sleep_time=0)


CASOS = (
    CasoDeConferencia(
        'sem a contagem "Documentos encontrados: N"',
        _PAGINA_1,
        trocar("Documentos encontrados:", "Documentos listados:"),
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
    ),
    # Lida como busca vazia, a escolha com o link no singular não chegava à página 1.
    CasoDeConferencia(
        'página 1 sem documentos depois da escolha de "1 documento encontrado"',
        texto_do_sample("tjpe", "cjsg/um_documento_resultado.html"),
        trocar('class="resultadoIndexHid"', 'class="outro"'),
        lambda pagina_1: _baixar(
            pagina_1,
            paginas=[1],
            escolha=_ESCOLHA_UM_DOCUMENTO(),
            pesquisa="inventário",
            tipo_decisao="todos",
            meio_tramitacao="ELETRONICO",
        ),
    ),
    CasoDeConferencia(
        "página 2 sem documentos",
        texto_do_sample("tjpe", "cjsg/simples_pagina_02.xml"),
        trocar('class="resultadoIndexHid"', 'class="outro"'),
        lambda pagina_2: _baixar(_PAGINA_1(), pagina_2, paginas=[1, 2]),
    ),
    # A resposta AJAX sem a tabela da lista, como a de sessão JSF expirada.
    CasoDeConferencia(
        "página 2 sem a tabela resultadoDataTable",
        texto_do_sample("tjpe", "cjsg/simples_pagina_02.xml"),
        trocar(":resultadoDataTable", ":outraTabela"),
        lambda pagina_2: _baixar(_PAGINA_1(), pagina_2, paginas=[1, 2]),
    ),
    CasoDeConferencia(
        "página 1 com um documento a menos que os 5 da página",
        _PAGINA_1,
        trocar_o_ultimo('class="resultadoIndexHid"', 'class="outro"'),
        lambda pagina_1: _baixar(pagina_1, paginas=[1]),
        pagina_cheia=True,
    ),
)
