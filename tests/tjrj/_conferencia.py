"""Casos de TJRJ no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjrj import download
from juscraper.courts.tjrj.schemas import InputCJSGTJRJ
from tests._conferencia import CasoDeConferencia, json_do_sample, lista_vazia, responder, sem_chave, um_item_a_menos
from tests.tjrj._cjsg import sem_formulario


def _baixar(*respostas, paginas):
    """O XHR de resultados com ``responder``; o formulário que registra a busca fica de fora."""
    with sem_formulario():
        inp = InputCJSGTJRJ(pesquisa="dano moral", competencia="1", paginas=paginas)
        return download.ColetaDoCjsg(inp, "1", str, responder(*respostas), sleep_time=0).baixar(None)


_PAGINA_1 = json_do_sample("tjrj", "cjsg/xhr_page_01.json")

CASOS = (
    CasoDeConferencia("sem d.TotalDocs", _PAGINA_1, sem_chave("d", "TotalDocs"), lambda r: _baixar(r, paginas=[1])),
    CasoDeConferencia(
        "página 2 sem d.DocumentosConsulta",
        json_do_sample("tjrj", "cjsg/xhr_page_02.json"),
        sem_chave("d", "DocumentosConsulta"),
        lambda r: _baixar(_PAGINA_1(), r, paginas=[1, 2]),
    ),
    # A página única com a contagem positiva e sem itens (resposta de erro, markup novo) não vira busca vazia.
    CasoDeConferencia(
        "página única com TotalDocs 2 e DocumentosConsulta vazia",
        json_do_sample("tjrj", "cjsg/xhr_single_page.json"),
        lista_vazia("d", "DocumentosConsulta"),
        lambda r: _baixar(r, paginas=None),
    ),
    CasoDeConferencia(
        "página 1 com um documento a menos que os 10 por página",
        _PAGINA_1,
        um_item_a_menos("d", "DocumentosConsulta"),
        lambda r: _baixar(r, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 1 sem a janela de decisões (d.ResultConsulta)",
        _PAGINA_1,
        sem_chave("d", "ResultConsulta"),
        lambda r: _baixar(r, paginas=[1]),
    ),
)
