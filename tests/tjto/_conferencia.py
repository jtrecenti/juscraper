"""Casos de TJTO no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjto.download import TODAS_AS_INSTANCIAS, cjsg_download_manager
from juscraper.courts.tjto.schemas import InputCJSGTJTO
from tests._conferencia import CasoDeConferencia, mutacao_que_troca, responder, texto_do_sample, trocar_o_ultimo


def _baixar(*respostas, paginas):
    return cjsg_download_manager(
        InputCJSGTJTO(pesquisa="alimentos avoengos", paginas=paginas),
        escopo=TODAS_AS_INSTANCIAS,
        request_fn=responder(*respostas),
        sleep_time=0,
    )


def _sem_documentos(html: str) -> str:
    """Troca os documentos do painel pelo aviso de nenhum documento, que o portal põe no lugar deles."""
    painel = '<div class="panel panel-default panel-document">'
    aviso = '<div id="message_result_empty">Nenhum documento encontrado</div>'
    return html.replace("container align-self-center", "outro-bloco").replace(painel, painel + aviso)


_PAGINA_1 = texto_do_sample("tjto", "cjsg/results_normal_page_01.html")

CASOS = (
    # Busca de página única: sem a contagem da aba, não há o "(N resultados)" da paginação.
    CasoDeConferencia(
        "sem a contagem da aba",
        texto_do_sample("tjto", "cjsg/single_page.html"),
        mutacao_que_troca('class="num_minuta"', 'class="outra"'),
        lambda html: _baixar(html, paginas=[1]),
    ),
    CasoDeConferencia(
        "página 2 sem o painel de documentos",
        texto_do_sample("tjto", "cjsg/results_normal_page_02.html"),
        mutacao_que_troca("panel-document", "outro-painel"),
        lambda html: _baixar(_PAGINA_1(), html, paginas=[1, 2]),
    ),
    # A página única com a contagem positiva e sem itens (o aviso de nenhum documento) não vira busca vazia.
    CasoDeConferencia(
        "página única com a aba (9) e o aviso de nenhum documento",
        texto_do_sample("tjto", "cjsg/single_page.html"),
        _sem_documentos,
        lambda html: _baixar(html, paginas=None),
    ),
    CasoDeConferencia(
        "página 1 com um documento a menos que os 20 por página",
        _PAGINA_1,
        trocar_o_ultimo("container align-self-center", "outro-bloco"),
        lambda html: _baixar(html, paginas=[1]),
        pagina_cheia=True,
    ),
)
