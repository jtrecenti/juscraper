"""Casos de TJPB no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.courts.tjpb.download import _RESPOSTA, cjsg_download_manager
from juscraper.courts.tjpb.schemas import InputCJSGTJPB
from tests._conferencia import casos_json, responder


def _baixar(*respostas, paginas):
    return cjsg_download_manager(
        InputCJSGTJPB(pesquisa="dano moral", paginas=paginas), request_fn=responder("", *respostas), sleep_time=0
    )  # "" é o GET do token XSRF


CASOS = casos_json("tjpb", _RESPOSTA, _baixar)
