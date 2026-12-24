"""Raspador autenticado e processos dos contratos offline do PDPJ."""
from __future__ import annotations

from typing import Any

import juscraper as jus
from tests._helpers import jwt_de_teste

# Os testes mockam a rede e nunca enviam o token para fora.
FAKE_TOKEN = jwt_de_teste()
PROC = "10029886420194014100"
OUTRO = "00000011120248260100"
# Como saem em ``processo`` e nos avisos (#12).
PROC_CNJ = "1002988-64.2019.4.01.4100"
OUTRO_CNJ = "0000001-11.2024.8.26.0100"

# Método -> (sufixo do endpoint, sample do processo que responde bem).
METODOS_DE_LISTA = {
    "cpopg": ("", "cpopg/processo_encontrado.json"),
    "documentos": ("/documentos", "documentos/lista_normal.json"),
    "movimentos": ("/movimentos", "movimentos/lista_normal.json"),
    "partes": ("/partes", "partes/lista_normal.json"),
}


def _mk_scraper(**kwargs: Any):
    s = jus.scraper("pdpj", sleep_time=0, **kwargs)
    s.auth(FAKE_TOKEN)
    return s
