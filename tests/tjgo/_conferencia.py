"""Casos de TJGO no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjgo.download import cjsg_download
from juscraper.utils.pagination import selecao_de_paginas
from tests._conferencia import CasoDeConferencia, bytes_do_sample, responder, trocar


def _baixar(pagina_1):
    """A busca abre na página 1; o primeiro pedido é o GET do formulário."""
    return cjsg_download(
        "dano moral",
        selecao_de_paginas([1]),
        request_fn=responder("", pagina_1),
        id_instancia="",
        id_area="",
        id_serventia_subtipo="",
        data_publicacao_inicio="",
        data_publicacao_fim="",
        numero_processo="",
        qtde_itens_pagina=10,
        sleep_time=0,
    )


CASOS = (
    # Do #809: resultados sem a contagem do ``legend`` são markup novo, não página única.
    CasoDeConferencia(
        "sem a contagem do legend",
        bytes_do_sample("tjgo", "cjsg/results_normal_page_01.html"),
        trocar(b'class="formLocalizarLegenda"', b'class="outra-classe"'),
        _baixar,
    ),
)
