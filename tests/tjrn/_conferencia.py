"""Casos de TJRN no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjrn.download import _RESPOSTA, cjsg_download_manager
from juscraper.courts.tjrn.schemas import InputCJSGTJRN
from tests._conferencia import casos_json, responder


def _baixar(*respostas, paginas):
    inp = InputCJSGTJRN(pesquisa="dano moral", paginas=paginas)
    return cjsg_download_manager(inp, request_fn=responder(*respostas), sleep_time=0)


CASOS = casos_json("tjrn", _RESPOSTA, _baixar)
