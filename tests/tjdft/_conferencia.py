"""Casos de TJDFT no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjdft.download import _RESPOSTA, cjsg_download
from juscraper.courts.tjdft.schemas import InputCJSGTJDFT
from tests._conferencia import casos_json, responder


def _baixar(*respostas, paginas):
    inp = InputCJSGTJDFT(pesquisa="dano moral", paginas=paginas)
    return cjsg_download(inp, request_fn=responder(*respostas), sleep_time=0)


CASOS = casos_json("tjdft", _RESPOSTA, _baixar)
