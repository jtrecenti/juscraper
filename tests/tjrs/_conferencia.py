"""Casos de TJRS no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjrs.download import _RESPOSTA, cjsg_download_manager
from juscraper.courts.tjrs.schemas import InputCJSGTJRS
from tests._conferencia import casos_json, responder


def _baixar(*respostas, paginas):
    return cjsg_download_manager(
        InputCJSGTJRS(pesquisa="dano moral", paginas=paginas), request_fn=responder(*respostas), sleep_time=0
    )


CASOS = casos_json("tjrs", _RESPOSTA, _baixar)
