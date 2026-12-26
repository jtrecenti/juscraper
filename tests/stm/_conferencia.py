"""Casos de STM no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from typing import Any

from juscraper.courts.stm.download import cjsg_contagem, cjsg_download_manager
from juscraper.courts.stm.listar_processos_download import processos_contagem, processos_download_manager
from juscraper.courts.stm.sessoes_download import baixar_pauta, sessoes_download_manager
from juscraper.utils.pagination import selecao_de_paginas
from tests._conferencia import (
    CasoDeConferencia,
    json_do_sample,
    mutacao_que_troca,
    responder,
    sem_chave,
    texto_do_sample,
    trocar_o_ultimo,
    um_item_a_menos,
)

_SESSOES_1 = json_do_sample("stm", "sessoes/todas_pagina_01.json")
_PAUTA = json_do_sample("stm", "pautas/pauta_38_processos.json")
_SESSAO_DA_PAUTA = "721758561837668016358601900343"


def _sessoes(*respostas: Any, paginas: list[int]) -> object:
    return sessoes_download_manager(
        selecao_de_paginas(paginas), request_fn=responder(*respostas), sleep_time=0
    )


def _pauta(resposta: Any) -> object:
    """A pauta com o trecho seguinte vazio, que só é pedido quando faltam processos."""
    vazio = {"draw": "1", "recordsTotal": 38, "recordsFiltered": 38, "data": []}
    return baixar_pauta(responder(resposta, vazio), _SESSAO_DA_PAUTA)


CASOS: tuple[CasoDeConferencia, ...] = (
    CasoDeConferencia(
        "sem o contador de documentos",
        texto_do_sample("stm", "cjsg/results_normal_page_01.html"),
        mutacao_que_troca('class="row message"', 'class="row"'),
        cjsg_contagem,
    ),
    CasoDeConferencia(
        "página 2 sem documentos",
        texto_do_sample("stm", "cjsg/results_normal_page_02.html"),
        mutacao_que_troca('data-id="numero_processo"', 'data-id="outro"'),
        lambda pagina_2: cjsg_download_manager(
            '"corrupção ativa"',
            selecao_de_paginas([1, 2]),
            request_fn=responder(texto_do_sample("stm", "cjsg/results_normal_page_01.html")(), pagina_2),
            sleep_time=0,
        ),
    ),
    CasoDeConferencia(
        "página 1 com um documento a menos que os 100 por página",
        texto_do_sample("stm", "cjsg/results_normal_page_01.html"),
        trocar_o_ultimo('data-id="numero_processo"', 'data-id="outro"'),
        lambda pagina_1: cjsg_download_manager(
            '"corrupção ativa"', selecao_de_paginas([1]), request_fn=responder(pagina_1), sleep_time=0
        ),
        pagina_cheia=True,
    ),
    CasoDeConferencia(
        "sessões sem recordsTotal", _SESSOES_1, sem_chave("recordsTotal"), lambda p1: _sessoes(p1, paginas=[1])
    ),
    CasoDeConferencia(
        "sessões: página 4 sem a lista data",
        json_do_sample("stm", "sessoes/todas_pagina_04.json"),
        sem_chave("data"),
        lambda p4: _sessoes(_SESSOES_1(), p4, paginas=[1, 4]),
    ),
    CasoDeConferencia(
        "sessões: página 1 com uma sessão a menos que as 100 por página",
        _SESSOES_1,
        um_item_a_menos("data"),
        lambda p1: _sessoes(p1, paginas=[1]),
        pagina_cheia=True,
    ),
    CasoDeConferencia("pauta sem recordsTotal", _PAUTA, sem_chave("recordsTotal"), _pauta),
    CasoDeConferencia("pauta com um processo a menos que o recordsTotal", _PAUTA, um_item_a_menos("data"), _pauta),
)

# Busca de processos (``listar_processos``): o mesmo contador e o mesmo aviso
# de busca vazia, com páginas de 200 processos.
#: O menu "Filtrar por", pedido antes da busca para conferir o ``orgao``.
_MENU_DOS_PROCESSOS = texto_do_sample("stm", "processos/opcoes.html")
_AER_FISICO: dict[str, Any] = {"orgao": "1ª AUDITORIA(AER) DA 1ª CJM", "meio": "FÍSICO"}
CASOS += (
    CasoDeConferencia(
        "processos: sem o contador de documentos",
        texto_do_sample("stm", "processos/results_normal_page_01.html"),
        mutacao_que_troca('class="row message"', 'class="row"'),
        processos_contagem,
    ),
    CasoDeConferencia(
        "processos: página 2 sem processos",
        texto_do_sample("stm", "processos/results_normal_page_02.html"),
        mutacao_que_troca('<div class="row-title">Capa do Processo</div>', '<div class="row-title">Outra</div>'),
        lambda pagina_2: processos_download_manager(
            "",
            selecao_de_paginas([1, 2]),
            request_fn=responder(
                _MENU_DOS_PROCESSOS(), texto_do_sample("stm", "processos/results_normal_page_01.html")(), pagina_2
            ),
            sleep_time=0,
            **_AER_FISICO,
        ),
    ),
    CasoDeConferencia(
        "processos: página 1 com um processo a menos que os 200 por página",
        texto_do_sample("stm", "processos/results_normal_page_01.html"),
        trocar_o_ultimo('<div class="row-title">Capa do Processo</div>', '<div class="row-title">Outra</div>'),
        lambda pagina_1: processos_download_manager(
            "",
            selecao_de_paginas([1]),
            request_fn=responder(_MENU_DOS_PROCESSOS(), pagina_1),
            sleep_time=0,
            **_AER_FISICO,
        ),
        pagina_cheia=True,
    ),
)
